"""Tests for step 3.2. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import openai
import pytest

from main import (
    INSTRUCTIONS,
    TOOL_NAME,
    BreakfastQuery,
    ForAPerson,
    Hotel,
    answer,
    breakfast_function,
    recorded_client,
    run_call,
)

SUNDAY = "Hello, what time does breakfast start on Sunday?"


def converse(*names: str) -> tuple[str | ForAPerson, Hotel, list[dict]]:
    hotel = Hotel()
    client, sent = recorded_client(*names)
    result = answer(client, SUNDAY, hotel)
    return result, hotel, [json.loads(request.content) for request in sent]


# The tool definition.


def test_the_function_has_the_responses_api_shape_with_a_strict_schema():
    assert breakfast_function() == {
        "type": "function",
        "name": TOOL_NAME,
        "description": "The Acme Riverside Hotel's breakfast times for one day of the week.",
        "parameters": BreakfastQuery.model_json_schema(),
        "strict": True,
    }


def test_every_request_sends_the_tool_the_instructions_and_store_off():
    _, _, bodies = converse("asks_for_sunday", "answers_sunday")
    for body in bodies:
        assert (body["tools"], body["instructions"], body["store"]) == ([breakfast_function()], INSTRUCTIONS, False)


# One round trip.


def test_a_call_runs_the_tool_once_with_the_parsed_arguments_and_gives_the_answer():
    result, hotel, bodies = converse("asks_for_sunday", "answers_sunday")
    assert result == "Hello, breakfast on Sunday is served from 7:30 to 11:00 in the river room. Enjoy your stay!"
    assert (hotel.calls, len(bodies)) == ([BreakfastQuery(day="sunday")], 2)


def test_the_second_request_carries_the_guests_turn_the_call_and_its_output_with_the_same_call_id():
    _, _, bodies = converse("asks_for_sunday", "answers_sunday")
    assert bodies[0]["input"] == SUNDAY
    assert bodies[1]["input"] == [
        {"role": "user", "content": SUNDAY},
        {
            "type": "function_call",
            "call_id": "call_acme_recorded_01_1",
            "name": TOOL_NAME,
            "arguments": '{"day": "sunday"}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_acme_recorded_01_1",
            "output": "Breakfast on Sunday is served from 7:30 to 11:00 in the river room.",
        },
    ]
    assert "previous_response_id" not in bodies[1]


def test_two_calls_get_two_outputs_in_order():
    result, hotel, bodies = converse("asks_for_two_days", "answers_two_days")
    assert result.startswith("Hello, breakfast is served from 7:30 to 11:00 on both")  # type: ignore[union-attr]
    assert hotel.calls == [BreakfastQuery(day="saturday"), BreakfastQuery(day="sunday")]
    items = bodies[1]["input"]
    assert [(item.get("type"), item.get("call_id")) for item in items] == [
        (None, None),
        ("function_call", "call_acme_recorded_07_1"),
        ("function_call", "call_acme_recorded_07_2"),
        ("function_call_output", "call_acme_recorded_07_1"),
        ("function_call_output", "call_acme_recorded_07_2"),
    ]


def test_a_reply_that_needs_no_tool_is_the_draft_and_nothing_runs():
    result, hotel, bodies = converse("answers_directly")
    assert result.startswith("Hello, the front desk is open all night")  # type: ignore[union-attr]
    assert (hotel.calls, len(bodies)) == ([], 1)


def test_a_refusal_is_not_a_draft_in_either_response():
    assert converse("refused")[0] == ForAPerson("the model refused")
    assert converse("asks_for_sunday", "refused")[0] == ForAPerson("the model refused")


def test_a_reply_with_no_text_is_not_a_draft():
    assert converse("answers_with_nothing")[0] == ForAPerson("the reply holds no draft")
    assert converse("asks_for_sunday", "answers_with_nothing")[0] == ForAPerson("the reply holds no draft")


def test_a_reply_of_only_spaces_is_not_a_draft():
    assert converse("answers_with_spaces")[0] == ForAPerson("the reply holds no draft")
    assert converse("asks_for_sunday", "answers_with_spaces")[0] == ForAPerson("the reply holds no draft")


def test_a_refusal_beside_a_call_is_a_refusal_and_the_tool_never_runs():
    result, hotel, bodies = converse("refused_with_call", "answers_sunday")
    assert (result, hotel.calls, len(bodies)) == (ForAPerson("the model refused"), [], 1)


# Arguments are a JSON string the model wrote: parsed and validated before anything runs.


@pytest.mark.parametrize("name", ["asks_with_text_arguments", "asks_with_lax_arguments", "asks_with_a_number"])
def test_arguments_that_are_not_a_valid_query_never_reach_the_tool(name):
    result, hotel, bodies = converse(name, "answers_sunday")
    assert (result, hotel.calls, len(bodies)) == (ForAPerson("the tool input is not valid"), [], 1)


def test_a_tool_the_model_was_not_given_never_runs():
    result, hotel, bodies = converse("asks_for_other_tool", "answers_sunday")
    assert (result, hotel.calls, len(bodies)) == (ForAPerson("the model asked for a tool it was not given"), [], 1)


def test_a_second_call_is_not_answered_here():
    result, hotel, _ = converse("asks_for_sunday", "asks_again")
    assert (result, hotel.calls) == (ForAPerson("the model asked for another tool"), [BreakfastQuery(day="sunday")])


def test_an_incomplete_response_is_not_a_draft():
    assert converse("asks_for_sunday", "cut_off")[0] == ForAPerson("the reply did not complete: incomplete")
    result, hotel, _ = converse("cut_off")
    assert (result, hotel.calls) == (ForAPerson("the reply did not complete: incomplete"), [])


# run_call on calls made in the test.


def call(arguments: str, name: str = TOOL_NAME) -> openai.types.responses.ResponseFunctionToolCall:
    return openai.types.responses.ResponseFunctionToolCall(
        type="function_call", call_id="call_acme_test", name=name, arguments=arguments
    )


def test_run_call_answers_with_the_calls_own_id():
    assert run_call(call('{"day": "monday"}'), Hotel()) == {
        "type": "function_call_output",
        "call_id": "call_acme_test",
        "output": "Breakfast on Monday is served from 7:00 to 10:00 in the river room.",
    }


@pytest.mark.parametrize("arguments", ["", "{}", '{"day": "Sunday"}', '["sunday"]', '{"day": "sunday"} trailing'])
def test_run_call_refuses_arguments_that_are_not_a_query(arguments):
    hotel = Hotel()
    assert run_call(call(arguments), hotel) == ForAPerson("the tool input is not valid")
    assert hotel.calls == []
