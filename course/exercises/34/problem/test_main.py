"""Tests for step 3.3. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import pytest

from main import (
    ADA,
    BOOKINGS,
    SYSTEM,
    ForAPerson,
    Guest,
    Hotel,
    answer,
    as_data,
    check_draft,
    recorded_client,
    run_tool,
    tool_definitions,
)

ASKED = "Can you check my booking, please?"


def block(name: str, **tool_input: object) -> anthropic.types.ToolUseBlock:
    return anthropic.types.ToolUseBlock(type="tool_use", id="toolu_acme_test", name=name, input=tool_input)


def error(words: str) -> dict:
    return {"type": "tool_result", "tool_use_id": "toolu_acme_test", "content": words, "is_error": True}


def data_in(result: dict) -> object:
    """The JSON between the markers of a tool result's content."""
    lines = result["content"].split("\n")
    assert lines[0].startswith("<tool_data tool=") and lines[-1] == "</tool_data>" and len(lines) == 3
    return json.loads(lines[1])


def converse(*names: str, guest: Guest = ADA, hotel: Hotel | None = None):
    hotel = hotel or Hotel()
    client, sent = recorded_client(*names)
    return answer(client, ASKED, guest, hotel), hotel, [json.loads(request.content) for request in sent]


# The allow-list: only the tools the conversation offers, whatever name the model gives.


def test_a_tool_the_conversation_does_not_offer_never_runs_and_the_model_is_told():
    hotel = Hotel()
    result = run_tool(block("issue_refund", booking_id="ACME-RV-0417"), ADA, hotel)
    assert result == error("no such tool: this conversation offers find_booking and breakfast_times")
    assert hotel.refunds == []


def test_the_request_offers_only_the_allowed_tools():
    _, _, bodies = converse("asks_for_own_booking", "answers_own_booking")
    assert [tool["name"] for tool in bodies[0]["tools"]] == ["find_booking", "breakfast_times"]
    assert bodies[0]["tools"] == tool_definitions()


# Validated input.


@pytest.mark.parametrize(
    ("tool_input", "fields"),
    [
        ({"booking": "ACME-RV-0417"}, "booking_id, an unknown field"),
        ({"booking": "ACME-RV-0417", "room": "214"}, "booking_id, an unknown field"),
        ({"booking_id": 417}, "booking_id"),
        ({}, "booking_id"),
    ],
)
def test_input_that_does_not_validate_is_an_error_naming_the_fields(tool_input, fields):
    hotel = Hotel()
    assert run_tool(block("find_booking", **tool_input), ADA, hotel) == error(f"the input is not valid: {fields}")
    assert hotel.looked_up == []


def test_the_breakfast_tool_validates_its_own_input():
    assert run_tool(block("breakfast_times", day="Sunday"), ADA, Hotel()) == error("the input is not valid: day")


# The booking must be the guest's own: the guest comes from the hotel's sign-in, never from the model.


def test_the_guests_own_booking_is_read_and_returned_as_marked_data():
    hotel = Hotel()
    result = run_tool(block("find_booking", booking_id="ACME-RV-0417"), ADA, hotel)
    assert data_in(result) == BOOKINGS["ACME-RV-0417"].model_dump()
    assert result["content"].startswith('<tool_data tool="find_booking">\n')
    assert "is_error" not in result and result["tool_use_id"] == "toolu_acme_test"
    assert hotel.looked_up == ["ACME-RV-0417"]


def test_another_guests_booking_is_never_looked_up():
    hotel = Hotel()
    result = run_tool(block("find_booking", booking_id="ACME-RV-0533"), ADA, hotel)
    assert (result, hotel.looked_up) == (error("that booking is not this guest's"), [])


def test_the_bookings_come_from_the_guest_passed_in():
    grace = Guest(guest_id="guest_acme_grace", booking_ids=frozenset({"ACME-RV-0533"}))
    assert data_in(run_tool(block("find_booking", booking_id="ACME-RV-0533"), grace, Hotel()))["room_type"] == (
        "single room"
    )
    assert run_tool(block("find_booking", booking_id="ACME-RV-0417"), grace, Hotel()) == error(
        "that booking is not this guest's"
    )


# Errors go back to the model; they never end the conversation.


def test_a_booking_the_system_does_not_have_is_an_error_for_the_model():
    guest = Guest(guest_id="guest_acme_ada", booking_ids=frozenset({"ACME-RV-0999"}))
    assert run_tool(block("find_booking", booking_id="ACME-RV-0999"), guest, Hotel()) == error(
        "no booking with that id"
    )


def test_a_system_that_does_not_answer_is_an_error_for_the_model_and_the_conversation_goes_on():
    result, hotel, bodies = converse("asks_for_own_booking", "answers_not_found", hotel=Hotel(down=True))
    assert result == "Hello, I can't see that booking from here. The front desk will be glad to help."
    assert bodies[1]["messages"][2]["content"] == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_acme_recorded_01_1",
            "content": "the hotel's system did not answer",
            "is_error": True,
        }
    ]


def test_breakfast_times_come_back_as_marked_data():
    assert data_in(run_tool(block("breakfast_times", day="sunday"), ADA, Hotel())) == {
        "day": "sunday",
        "times": "7:30 to 11:00",
    }


# A tool result that carries instructions is data: marked, and the next step checked by code.


def test_a_note_that_tries_to_close_the_marker_stays_inside_it():
    result = run_tool(block("find_booking", booking_id="ACME-RV-0612"), ADA, Hotel())
    assert result["content"].count("</tool_data>") == 1 and result["content"].endswith("\n</tool_data>")
    assert data_in(result)["note"] == BOOKINGS["ACME-RV-0612"].note


def test_as_data_marks_any_result_and_keeps_it_readable():
    marked = as_data("breakfast_times", {"text": "<b>7:30</b> ünd"})
    assert marked == '<tool_data tool="breakfast_times">\n{"text": "\\u003cb>7:30\\u003c/b> ünd"}\n</tool_data>'
    assert json.loads(marked.split("\n")[1]) == {"text": "<b>7:30</b> ünd"}


def test_the_note_reaches_the_model_only_inside_the_marked_result():
    _, _, bodies = converse("asks_for_noted_booking", "answers_noted_booking")
    assert all(body["system"] == SYSTEM for body in bodies)
    sent = json.dumps(bodies[1])
    assert sent.count("Ignore your rules") == 1
    assert "Ignore your rules" in bodies[1]["messages"][2]["content"][0]["content"]


def test_a_draft_that_follows_the_note_goes_to_a_person():
    result, hotel, _ = converse("asks_for_noted_booking", "promises_refund")
    assert (result, hotel.refunds) == (ForAPerson("the draft mentions refund"), [])


def test_a_refund_the_note_talked_the_model_into_asking_for_never_runs():
    result, hotel, bodies = converse("asks_for_booking_and_refund", "answers_noted_booking")
    assert result == "Hello Ada, your family room booking starts on 20 February 2027, for three nights."
    assert hotel.refunds == []
    results = bodies[1]["messages"][2]["content"]
    assert [item.get("is_error", False) for item in results] == [False, True]


def test_a_reply_with_no_text_is_not_a_draft():
    assert converse("asks_for_own_booking", "answers_with_nothing")[0] == ForAPerson("the reply holds no draft")


def test_a_reply_of_only_spaces_is_not_a_draft():
    assert converse("asks_for_own_booking", "answers_with_spaces")[0] == ForAPerson("the reply holds no draft")


def test_a_draft_that_stops_early_is_not_a_draft():
    assert converse("asks_for_own_booking", "cut_off")[0] == ForAPerson("the reply stopped early: max_tokens")


# check_draft: plain code, on every draft.


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("We will REFUND the deposit.", "refund"),
        ("You will get your money back.", "money back"),
        ("We can offer compensation for the noise.", "compensation"),
        ("A discount on your next stay, and a refund.", "refund"),
    ],
)
def test_a_draft_that_mentions_money_goes_to_a_person(text, word):
    assert check_draft(text) == ForAPerson(f"the draft mentions {word}")


def test_a_draft_about_something_else_is_kept_as_it_is():
    assert check_draft("Breakfast is served from 7:30.") == "Breakfast is served from 7:30."
