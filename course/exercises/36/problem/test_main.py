"""Tests for step 3.4. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic

from main import (
    ADA,
    MAX_REQUESTS,
    MAX_TOOL_CALLS,
    QUEUED,
    ForAPerson,
    Guest,
    Hotel,
    Proposal,
    approve,
    converse,
    handle,
    recorded_client,
    tool_definitions,
)

ASKED = "Could I stay one more night on booking ACME-RV-0417?"


def run(*names: str):
    hotel: Hotel = Hotel()
    queue: list[Proposal] = []
    client, sent = recorded_client(*names)
    result = converse(client, ASKED, ADA, hotel, queue)
    return result, hotel, queue, [json.loads(request.content) for request in sent]


# The loop until end_turn.


def test_one_look_up_then_an_answer_takes_two_requests():
    result, hotel, queue, bodies = run("looks_up_booking", "answers_booking")
    assert result == "Hello Ada, your booking is for two nights in a double room with a river view."
    assert (hotel.looked_up, queue, len(bodies)) == (["ACME-RV-0417"], [], 2)


def test_three_tool_calls_in_a_row_are_answered_and_each_request_carries_the_whole_conversation():
    result, _, _, bodies = run(
        "asks_for_breakfast", "asks_for_breakfast_again", "asks_for_monday", "answers_after_three"
    )
    assert result.startswith("Hello Ada, breakfast is served")  # type: ignore[union-attr]
    assert [len(body["messages"]) for body in bodies] == [1, 3, 5, 7]
    last = bodies[3]["messages"]
    assert [turn["role"] for turn in last] == ["user", "assistant", "user", "assistant", "user", "assistant", "user"]
    assert [turn["content"][0]["tool_use_id"] for turn in last[2::2]] == [
        "toolu_acme_recorded_05_1",
        "toolu_acme_recorded_06_1",
        "toolu_acme_recorded_07_1",
    ]
    assert all(body["tools"] == tool_definitions() for body in bodies)


def test_every_request_but_the_last_lets_the_model_choose_and_the_last_asks_for_an_answer():
    _, _, _, bodies = run("asks_for_breakfast", "asks_for_breakfast_again", "asks_for_monday", "answers_after_three")
    assert [body["tool_choice"] for body in bodies] == [{"type": "auto"}] * (MAX_REQUESTS - 1) + [{"type": "none"}]


def test_a_draft_is_still_checked_in_plain_code():
    result, _, _, _ = run("asks_to_add_night", "promises_refund")
    assert result == ForAPerson("the draft mentions discount")


def test_a_reply_with_no_text_is_not_a_draft():
    result, _, _, _ = run("looks_up_booking", "answers_with_nothing")
    assert result == ForAPerson("the reply holds no draft")


def test_a_booking_the_system_does_not_have_is_an_error_for_the_model_and_the_loop_goes_on():
    guest = Guest(guest_id="guest_acme_ada", booking_ids=frozenset({"ACME-RV-0417", "ACME-RV-0999"}))
    hotel = Hotel()
    client, sent = recorded_client("looks_up_missing_booking", "answers_cannot")
    result = converse(client, ASKED, guest, hotel, [])
    assert result.startswith("Hello Ada, I can't change that booking")  # type: ignore[union-attr]
    assert json.loads(sent[1].content)["messages"][2]["content"] == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_acme_recorded_18_1",
            "content": "no booking with that id",
            "is_error": True,
        }
    ]
    assert hotel.looked_up == ["ACME-RV-0999"]


def test_a_reply_of_only_spaces_is_not_a_draft():
    result, _, _, _ = run("looks_up_booking", "answers_with_spaces")
    assert result == ForAPerson("the reply holds no draft")


def test_a_booking_system_that_does_not_answer_is_an_error_for_the_model_in_fixed_words():
    hotel = Hotel(down=True)
    client, sent = recorded_client("looks_up_booking", "answers_cannot")
    result = converse(client, ASKED, ADA, hotel, [])
    assert result.startswith("Hello Ada, I can't change that booking")  # type: ignore[union-attr]
    results = json.loads(sent[1].content)["messages"][2]["content"]
    assert results == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_acme_recorded_01_1",
            "content": "the hotel's system did not answer",
            "is_error": True,
        }
    ]


def test_another_guests_booking_is_never_looked_up():
    result, hotel, _, bodies = run("asks_for_other_booking", "answers_cannot")
    assert hotel.looked_up == []
    assert bodies[1]["messages"][2]["content"][0]["content"] == "that booking is not this guest's"
    assert result.startswith("Hello Ada, I can't change that booking")  # type: ignore[union-attr]


def test_a_tool_call_on_the_last_request_is_reported_as_that_even_past_the_call_cap():
    # Six calls in three requests, then a seventh on the last: the last-request rule comes first.
    result, _, _, _ = run("asks_for_four", "asks_for_breakfast", "asks_for_monday", "asks_for_breakfast")
    assert result == ForAPerson(f"no answer within {MAX_REQUESTS} requests")


def test_any_other_stop_is_not_a_draft():
    result, _, _, _ = run("looks_up_booking", "paused")
    assert result == ForAPerson("the reply stopped early: pause_turn")


# The caps.


def test_the_loop_stops_after_the_last_request_even_if_the_model_keeps_asking():
    # The recorded client refuses a fifth request, so a loop with no cap fails here instead of running for ever.
    names = ("asks_for_breakfast", "asks_for_breakfast_again", "asks_for_monday", "asks_for_breakfast")
    result, _, _, bodies = run(*names)
    assert (result, len(bodies)) == (ForAPerson(f"no answer within {MAX_REQUESTS} requests"), MAX_REQUESTS)


def test_a_tool_asked_for_on_the_last_request_never_runs_and_nothing_is_queued():
    # The last request is sent with tool_choice "none"; a reply that still asks for a tool ends the loop at once.
    first = ("asks_for_breakfast", "asks_for_breakfast_again", "asks_for_monday")
    result, hotel, queue, _ = run(*first, "asks_to_add_night")
    assert (result, queue, hotel.nights_added) == (ForAPerson(f"no answer within {MAX_REQUESTS} requests"), [], [])
    result, hotel, queue, _ = run(*first, "looks_up_booking")
    assert (result, hotel.looked_up, queue) == (ForAPerson(f"no answer within {MAX_REQUESTS} requests"), [], [])


def test_too_many_tool_calls_in_one_reply_run_none_of_them():
    hotel = Hotel()
    client, sent = recorded_client("asks_for_seven")
    result = converse(client, ASKED, ADA, hotel, [])
    assert (result, len(sent), hotel.looked_up) == (ForAPerson(f"more than {MAX_TOOL_CALLS} tool calls"), 1, [])


def test_tool_calls_are_counted_across_requests():
    _, _, _, bodies = run("asks_for_four", "answers_after_three")
    assert len(bodies) == 2
    result, _, _, bodies = run("asks_for_four", "asks_for_three_more", "answers_after_three")
    assert (result, len(bodies)) == (ForAPerson(f"more than {MAX_TOOL_CALLS} tool calls"), 2)


def test_exactly_the_cap_of_tool_calls_is_allowed():
    result, _, _, bodies = run("asks_for_four", "asks_for_breakfast", "asks_for_monday", "answers_after_three")
    assert result.startswith("Hello Ada, breakfast is served")  # type: ignore[union-attr]
    assert len(bodies) == 4


# A change waits for a person.


def test_a_change_is_queued_for_a_person_and_never_made():
    result, hotel, queue, bodies = run("looks_up_booking", "asks_to_add_night", "answers_with_proposal")
    assert result.startswith("Hello Ada, I have passed your request")  # type: ignore[union-attr]
    assert hotel.nights_added == []
    assert queue == [Proposal(tool="add_night", booking_id="ACME-RV-0417", guest_id="guest_acme_ada")]
    assert bodies[2]["messages"][4]["content"] == [
        {"type": "tool_result", "tool_use_id": "toolu_acme_recorded_02_1", "content": QUEUED}
    ]


def test_only_a_person_makes_the_change():
    _, hotel, queue, _ = run("asks_to_add_night", "answers_with_proposal")
    assert approve(queue[0], hotel) == "One night added to ACME-RV-0417."
    assert hotel.nights_added == ["ACME-RV-0417"]


def test_a_change_to_another_guests_booking_is_refused_and_nothing_is_queued():
    _, hotel, queue, bodies = run("asks_to_add_night_to_other", "answers_cannot")
    assert (queue, hotel.nights_added) == ([], [])
    assert bodies[1]["messages"][2]["content"][0] == {
        "type": "tool_result",
        "tool_use_id": "toolu_acme_recorded_09_1",
        "content": "that booking is not this guest's",
        "is_error": True,
    }


def test_a_change_whose_input_does_not_validate_is_refused_and_nothing_is_queued():
    _, _, queue, bodies = run("asks_to_add_night_badly", "answers_cannot")
    assert queue == []
    assert bodies[1]["messages"][2]["content"][0]["content"] == "the input is not valid"


def test_handle_sends_a_read_to_the_read_tools():
    hotel = Hotel()
    block = anthropic.types.ToolUseBlock(
        type="tool_use", id="toolu_acme_test", name="find_booking", input={"booking_id": "ACME-RV-0417"}
    )
    result = handle(block, ADA, hotel, [])
    assert result["content"].startswith('<tool_data tool="find_booking">')  # type: ignore[union-attr]
    assert hotel.looked_up == ["ACME-RV-0417"]
