"""Tests for step 3.1. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import pytest

from main import (
    SYSTEM,
    TOOL_NAME,
    BreakfastQuery,
    ForAPerson,
    Hotel,
    answer,
    breakfast_tool,
    recorded_client,
    run_tool,
)

SUNDAY = "Hello, what time does breakfast start on Sunday?"


def converse(*names: str) -> tuple[str | ForAPerson, Hotel, list[dict]]:
    hotel = Hotel()
    client, sent = recorded_client(*names)
    result = answer(client, SUNDAY, hotel)
    return result, hotel, [json.loads(request.content) for request in sent]


# The tool definition.


def test_the_tool_has_a_name_a_description_a_strict_flag_and_the_query_schema():
    assert breakfast_tool() == {
        "name": TOOL_NAME,
        "description": "The Acme Riverside Hotel's breakfast times for one day of the week.",
        "input_schema": BreakfastQuery.model_json_schema(),
        "strict": True,
    }


def test_the_input_schema_allows_one_day_and_nothing_else():
    schema = breakfast_tool()["input_schema"]
    assert schema["required"] == ["day"] and schema["additionalProperties"] is False
    assert schema["properties"]["day"]["enum"][-1] == "sunday"


def test_every_request_sends_the_tool():
    _, _, bodies = converse("asks_for_sunday", "answers_sunday")
    assert [body["tools"] for body in bodies] == [[breakfast_tool()], [breakfast_tool()]]
    assert all(body["system"] == SYSTEM for body in bodies)


# One round trip.


def test_a_request_for_the_tool_runs_it_once_with_the_validated_input_and_gives_the_answer():
    result, hotel, bodies = converse("asks_for_sunday", "answers_sunday")
    assert result == "Hello, breakfast on Sunday is served from 7:30 to 11:00 in the river room. Enjoy your stay!"
    assert hotel.calls == [BreakfastQuery(day="sunday")]
    assert len(bodies) == 2


def test_the_second_request_sends_the_reply_back_then_the_result_with_the_same_id():
    _, _, bodies = converse("asks_for_sunday", "answers_sunday")
    assert bodies[1]["messages"] == [
        {"role": "user", "content": SUNDAY},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Let me check Sunday's breakfast times."},
                {"type": "tool_use", "id": "toolu_acme_recorded_01_1", "name": TOOL_NAME, "input": {"day": "sunday"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_acme_recorded_01_1",
                    "content": "Breakfast on Sunday is served from 7:30 to 11:00 in the river room.",
                }
            ],
        },
    ]


def test_two_requests_for_the_tool_get_two_results_in_order_in_one_turn():
    result, hotel, bodies = converse("asks_for_two_days", "answers_two_days")
    assert result.startswith("Hello, breakfast is served from 7:30 to 11:00 on both")  # type: ignore[union-attr]
    assert hotel.calls == [BreakfastQuery(day="saturday"), BreakfastQuery(day="sunday")]
    results = bodies[1]["messages"][2]["content"]
    assert [item["tool_use_id"] for item in results] == ["toolu_acme_recorded_06_1", "toolu_acme_recorded_06_2"]
    assert len(bodies[1]["messages"]) == 3


def test_a_reply_that_needs_no_tool_is_the_draft_and_nothing_runs():
    result, hotel, bodies = converse("answers_directly")
    assert result.startswith("Hello, the front desk is open all night")  # type: ignore[union-attr]
    assert (hotel.calls, len(bodies)) == ([], 1)


def test_a_reply_with_no_text_is_not_a_draft():
    assert converse("answers_with_nothing")[0] == ForAPerson("the reply holds no draft")
    result, hotel, _ = converse("asks_for_sunday", "answers_with_nothing")
    assert (result, hotel.calls) == (ForAPerson("the reply holds no draft"), [BreakfastQuery(day="sunday")])


def test_a_reply_of_only_spaces_is_not_a_draft():
    assert converse("answers_with_spaces")[0] == ForAPerson("the reply holds no draft")
    assert converse("asks_for_sunday", "answers_with_spaces")[0] == ForAPerson("the reply holds no draft")


# What does not run.


def test_input_that_does_not_validate_never_reaches_the_tool():
    result, hotel, bodies = converse("asks_with_bad_input", "answers_sunday")
    assert (result, hotel.calls, len(bodies)) == (ForAPerson("the tool input is not valid"), [], 1)


def test_a_tool_the_model_was_not_given_never_runs():
    result, hotel, bodies = converse("asks_for_other_tool", "answers_sunday")
    assert (result, hotel.calls, len(bodies)) == (ForAPerson("the model asked for a tool it was not given"), [], 1)


def test_a_second_request_for_a_tool_is_not_answered_here():
    result, hotel, _ = converse("asks_for_sunday", "asks_again")
    assert result == ForAPerson("the reply stopped early: tool_use")
    assert hotel.calls == [BreakfastQuery(day="sunday")]


def test_a_reply_cut_off_after_the_tool_is_not_a_draft():
    result, _, _ = converse("asks_for_sunday", "cut_off")
    assert result == ForAPerson("the reply stopped early: max_tokens")


def test_a_first_reply_that_stops_early_is_not_a_draft():
    result, hotel, _ = converse("cut_off")
    assert (result, hotel.calls) == (ForAPerson("the reply stopped early: max_tokens"), [])


# run_tool on blocks made in the test.


def block(name: str = TOOL_NAME, **tool_input: object) -> anthropic.types.ToolUseBlock:
    return anthropic.types.ToolUseBlock(type="tool_use", id="toolu_acme_test", name=name, input=tool_input)


def test_run_tool_answers_with_the_blocks_own_id():
    result = run_tool(block(day="monday"), Hotel())
    assert result == {
        "type": "tool_result",
        "tool_use_id": "toolu_acme_test",
        "content": "Breakfast on Monday is served from 7:00 to 10:00 in the river room.",
    }


@pytest.mark.parametrize(
    "tool_input",
    [{}, {"day": "sunday", "room_number": "214"}, {"day": 7}, {"day": "Sunday"}],
)
def test_run_tool_refuses_input_that_is_missing_extra_of_the_wrong_type_or_not_a_day(tool_input):
    hotel = Hotel()
    assert run_tool(block(**tool_input), hotel) == ForAPerson("the tool input is not valid")
    assert hotel.calls == []
