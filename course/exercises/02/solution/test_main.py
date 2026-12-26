"""Tests for step 0.2. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import httpx2
import pytest

from main import MAX_TOKENS, MODEL, SYSTEM, TONIGHT, ForAPerson, Triage, first_script, recorded_client, triage

PARKING = TONIGHT[0][0]

# The first script's four surprises. These tests pass from the start: they show the problem that triage solves.


def test_first_script_works_on_the_reply_it_was_written_for():
    client, _ = recorded_client("sorted")
    assert first_script(client, PARKING) == {"intent": "parking", "urgent": False}


def test_first_script_crashes_on_a_reply_with_words_around_the_json():
    client, _ = recorded_client("chatty")
    with pytest.raises(json.JSONDecodeError):
        first_script(client, "What time does breakfast start on Sunday?")


def test_first_script_crashes_on_a_reply_cut_off_at_the_token_limit():
    client, _ = recorded_client("cut_off")
    with pytest.raises(json.JSONDecodeError):
        first_script(client, "The heating in room 214 is off.")


def test_first_script_accepts_an_intent_and_an_urgency_that_do_not_exist():
    client, _ = recorded_client("made_up")
    assert first_script(client, "Is the spa open late?") == {"intent": "spa", "urgent": "no"}


def test_first_script_crashes_when_the_service_is_overloaded():
    client, _ = recorded_client("overloaded")
    with pytest.raises(anthropic.OverloadedError):
        first_script(client, PARKING)


def test_by_default_the_sdk_sends_an_overloaded_call_three_times():
    # One call, three requests: the first and the SDK's two retries. Module 5 decides who retries, and how often.
    client, sent = recorded_client("overloaded", max_retries=anthropic.DEFAULT_MAX_RETRIES)
    with pytest.raises(anthropic.OverloadedError):
        first_script(client, PARKING)
    assert anthropic.DEFAULT_MAX_RETRIES == 2
    assert len(sent) == 3


def test_the_request_carries_the_model_the_limit_and_the_system_prompt():
    client, sent = recorded_client("sorted")
    first_script(client, PARKING)
    body = json.loads(sent[0].content)
    assert sent[0].url == httpx2.URL("https://api.anthropic.com/v1/messages")
    assert body == {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": PARKING}],
    }


# triage: the specification you implement.


def test_a_clean_reply_is_a_triage():
    client, _ = recorded_client("sorted")
    assert triage(client, PARKING) == Triage(intent="parking", urgent=False)


def test_a_reply_with_words_around_the_json_goes_to_a_person():
    client, _ = recorded_client("chatty")
    assert triage(client, "What time does breakfast start on Sunday?") == ForAPerson("the reply is not JSON")


def test_a_reply_cut_off_at_the_token_limit_goes_to_a_person():
    client, _ = recorded_client("cut_off")
    assert triage(client, "The heating in room 214 is off.") == ForAPerson("the reply stopped early: max_tokens")


def test_a_reply_with_values_that_do_not_exist_names_the_fields():
    client, _ = recorded_client("made_up")
    assert triage(client, "Is the spa open late?") == ForAPerson("the reply is not a triage: intent, urgent")


def test_an_overloaded_service_goes_to_a_person_with_the_status():
    client, _ = recorded_client("overloaded")
    assert triage(client, PARKING) == ForAPerson("the model service answered 529 (OverloadedError)")


def test_one_bad_reply_does_not_lose_the_night():
    client, sent = recorded_client(*(name for _, name in TONIGHT))
    results = [triage(client, text) for text, _ in TONIGHT]
    assert results[0] == Triage(intent="parking", urgent=False)
    assert all(isinstance(result, ForAPerson) for result in results[1:])
    assert len(sent) == len(TONIGHT)


# Replies made in the test itself: one rule each.


def reply(status: int, body: dict) -> anthropic.Anthropic:
    transport = httpx2.MockTransport(lambda request: httpx2.Response(status, json=body))
    return anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=transport), max_retries=0
    )


def message(*texts: str, stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_acme_test",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": text} for text in texts],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 70, "output_tokens": 10},
    }


def test_the_text_of_several_blocks_is_read_together():
    client = reply(200, message('{"intent": "booking", ', '"urgent": true}'))
    assert triage(client, "Please move my booking to Saturday.") == Triage(intent="booking", urgent=True)


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "stop_sequence"])
def test_any_stop_other_than_end_turn_goes_to_a_person(stop_reason):
    client = reply(200, message('{"intent": "other", "urgent": false}', stop_reason=stop_reason))
    assert triage(client, PARKING) == ForAPerson(f"the reply stopped early: {stop_reason}")


def test_a_field_the_shape_does_not_have_is_an_unknown_field():
    client = reply(200, message('{"intent": "parking", "urgent": false, "room": "214"}'))
    assert triage(client, PARKING) == ForAPerson("the reply is not a triage: an unknown field")


def test_a_field_name_that_repeats_the_guests_words_never_reaches_the_reason():
    text = "My card ending 4242 was charged twice for room 214."
    client = reply(200, message(json.dumps({"intent": "complaint", "urgent": True, text: "x", "card 4242": "y"})))
    assert triage(client, text) == ForAPerson("the reply is not a triage: an unknown field")


def test_known_and_unknown_fields_are_named_in_order():
    client = reply(200, message('{"intent": "spa", "guest name": "A. Guest"}'))
    assert triage(client, PARKING) == ForAPerson("the reply is not a triage: intent, urgent, an unknown field")


def test_a_missing_field_is_named():
    client = reply(200, message('{"intent": "parking"}'))
    assert triage(client, PARKING) == ForAPerson("the reply is not a triage: urgent")


def test_json_that_is_not_an_object_is_not_a_triage():
    client = reply(200, message('["parking", false]'))
    assert triage(client, PARKING) == ForAPerson("the reply is not a triage: reply")


def test_a_reply_with_no_text_is_not_json():
    client = reply(200, message())
    assert triage(client, PARKING) == ForAPerson("the reply is not JSON")


def test_the_text_yes_is_not_an_urgency():
    # Pydantic's lax mode would read "yes" as True. The triage is strict: the model must give a real true or false.
    client = reply(200, message('{"intent": "complaint", "urgent": "yes"}'))
    assert triage(client, PARKING) == ForAPerson("the reply is not a triage: urgent")


@pytest.mark.parametrize(
    ("status", "error_type", "name"),
    [
        (429, "rate_limit_error", "RateLimitError"),
        (500, "api_error", "InternalServerError"),
        (401, "authentication_error", "AuthenticationError"),
    ],
)
def test_an_error_status_goes_to_a_person_with_its_code_and_class(status, error_type, name):
    client = reply(status, {"type": "error", "error": {"type": error_type, "message": "Recorded error"}})
    assert triage(client, PARKING) == ForAPerson(f"the model service answered {status} ({name})")


def test_a_service_that_cannot_be_reached_goes_to_a_person():
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(refuse)), max_retries=0
    )
    assert triage(client, PARKING) == ForAPerson("the model service could not be reached")


def test_a_service_that_does_not_answer_in_time_goes_to_a_person():
    def too_slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("no answer in time", request=request)

    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(too_slow)), max_retries=0
    )
    assert triage(client, PARKING) == ForAPerson("the model service could not be reached")


def test_the_reason_never_repeats_the_guests_message():
    text = "My card ending 4242 was charged twice for room 214."
    for name in ("chatty", "cut_off", "made_up", "overloaded"):
        client, _ = recorded_client(name)
        result = triage(client, text)
        assert isinstance(result, ForAPerson)
        assert "4242" not in result.reason and "214" not in result.reason
