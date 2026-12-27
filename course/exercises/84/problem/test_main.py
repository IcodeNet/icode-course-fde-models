"""Tests for step 8.5. Both providers are played by invented recorded replies and streams (recorded.json): no network,
no key, no cost."""

import json

import pytest
from fastapi.testclient import TestClient

from main import (
    SCENARIOS,
    Review,
    ReviewError,
    Reviews,
    decide,
    load_pack,
    make_app,
    recorded_desk,
    relay,
)

PACK = load_pack()
PROVIDERS = ["anthropic", "openai"]


def parse(lines):
    """The events of a text/event-stream body, as the staff screen reads them."""
    events = []
    for block in "".join(lines).split("\n\n"):
        if block:
            event_line, data_line = block.split("\n")
            events.append((event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))))
    return events


def run(provider, scenario, reviews=None):
    message, note = SCENARIOS[scenario]
    desk, sent = recorded_desk(provider, scenario)
    reviews = reviews if reviews is not None else Reviews()
    return parse(relay(message, note, desk, PACK, reviews)), reviews, sent


def pending(text="Check-out is at 11:00 [CHECKIN-01].", citations=("CHECKIN-01",)):
    reviews = Reviews()
    reviews.items["draft-0001"] = Review("draft-0001", text, citations, "pending")
    return reviews


# The stream to the screen, on both providers.


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_draft_arrives_in_pieces_then_waits_for_a_person(provider):
    events, reviews, sent = run(provider, "checkout")
    kinds = [kind for kind, _ in events]
    assert kinds == ["delta", "delta", "delta", "ready"] and len(sent) == 3
    text = "".join(data["text"] for kind, data in events if kind == "delta")
    assert events[-1][1] == {"id": "draft-0001", "citations": ["CHECKIN-01"]}
    assert reviews.items["draft-0001"] == Review("draft-0001", text, ("CHECKIN-01",), "pending")
    assert reviews.log == []  # nobody has decided anything yet


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_message_the_rules_hand_over_gets_one_event_no_call_and_nothing_to_approve(provider):
    desk, sent = recorded_desk(provider, "checkout")
    reviews = Reviews()
    events = parse(relay("I would like a refund.", None, desk, PACK, reviews))
    assert events == [("handed_over", {"reason": "hand-over rule: Refunds and compensation"})]
    assert sent == [] and reviews.items == {}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_draft_that_fails_its_checks_at_the_end_is_replaced_and_never_offered(provider):
    events, reviews, _ = run(provider, "beyond")
    assert [kind for kind, _ in events][-1] == "handed_over"
    assert events[-1][1] == {"reason": "the draft cites a passage the look-up did not return: LUGGAGE-01"}
    assert reviews.items == {}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_stream_that_breaks_keeps_nothing_to_approve(provider):
    try:
        events, reviews, _ = run(provider, "broken")
    except Exception as error:
        pytest.fail(f"{type(error).__name__} stopped the stream to the screen")
    assert events[-1] == ("handed_over", {"reason": "the model could not answer: unavailable"})
    assert reviews.items == {}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_model_that_fails_at_the_triage_hands_the_message_over(provider):
    desk, _ = recorded_desk(provider, "overloaded")
    reviews = Reviews()
    message, note = SCENARIOS["checkout"]
    events = parse(relay(message, note, desk, PACK, reviews))
    assert events == [("handed_over", {"reason": "the model could not answer: unavailable"})] and reviews.items == {}


# A person decides.


def test_approve_marks_the_draft_approved_as_it_was_written():
    reviews = pending()
    review = decide(reviews, "draft-0001", "approve")
    assert review == Review("draft-0001", "Check-out is at 11:00 [CHECKIN-01].", ("CHECKIN-01",), "approved")
    assert reviews.items["draft-0001"] == review


def test_an_edit_is_approved_with_the_persons_words():
    reviews = pending()
    review = decide(reviews, "draft-0001", "edit", "Check-out is at 11:00, Ada [CHECKIN-01].")
    assert (review.status, review.text, review.edited) == ("approved", "Check-out is at 11:00, Ada [CHECKIN-01].", True)


def test_reject_marks_the_draft_rejected():
    assert decide(pending(), "draft-0001", "reject").status == "rejected"


@pytest.mark.parametrize("edited", [None, "", "   "])
def test_an_edit_with_no_text_is_refused_and_the_draft_stays_pending(edited):
    reviews = pending()
    with pytest.raises(ReviewError) as caught:
        decide(reviews, "draft-0001", "edit", edited)
    assert caught.value.status == 422 and reviews.items["draft-0001"].status == "pending"


def test_a_draft_is_decided_once():
    reviews = pending()
    decide(reviews, "draft-0001", "reject")
    with pytest.raises(ReviewError) as caught:
        decide(reviews, "draft-0001", "approve")
    assert caught.value.status == 409 and reviews.items["draft-0001"].status == "rejected"


def test_an_unknown_draft_is_not_found():
    with pytest.raises(ReviewError) as caught:
        decide(Reviews(), "draft-9999", "approve")
    assert caught.value.status == 404


def test_the_decision_log_holds_no_guest_text_and_no_draft_text():
    reviews = pending(text="Hello Ada, check-out is at 11:00 [CHECKIN-01].")
    decide(reviews, "draft-0001", "edit", "Dear Ada Lovelace, check-out is at 11:00 [CHECKIN-01].")
    assert reviews.log == [{"id": "draft-0001", "decision": "edit", "citations": ["CHECKIN-01"]}]


# The service (given), end to end.


@pytest.mark.parametrize("provider", PROVIDERS)
def test_through_the_service_a_draft_is_streamed_then_approved_by_a_person_and_nothing_is_sent(provider):
    desk, _ = recorded_desk(provider, "checkout")
    reviews = Reviews()
    app = make_app(lambda: desk, PACK, reviews)
    message, note = SCENARIOS["checkout"]
    with TestClient(app) as http:
        streamed = http.post("/drafts/stream", json={"text": message, "note": note})
        assert streamed.headers["content-type"].startswith("text/event-stream")
        kind, ready = parse([streamed.text])[-1]
        assert kind == "ready" and http.get(f"/drafts/{ready['id']}").json()["status"] == "pending"
        assert http.post(f"/drafts/{ready['id']}/decision", json={"decision": "approve"}).json()["status"] == "approved"
        assert http.post(f"/drafts/{ready['id']}/decision", json={"decision": "reject"}).status_code == 409
    assert not [route.path for route in app.routes if "send" in route.path]
