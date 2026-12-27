"""Tests for step 4.1. The model is played by recorded streams (recorded.json): no network, no API key, no cost."""

import json
from types import SimpleNamespace

from main import ForAPerson, Streamed, ToolCall, read_stream, recorded_client, stream_reply

SUNDAY = "Hello, what time does breakfast start on Sunday?"


def stream(name: str) -> tuple[Streamed | ForAPerson, list[str], list]:
    client, sent = recorded_client(name)
    screen: list[str] = []
    return stream_reply(client, SUNDAY, screen), screen, sent


def events(name: str) -> list:
    client, _ = recorded_client(name)
    return list(
        client.messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "x"}], stream=True)
    )


def test_the_request_asks_for_a_stream():
    _, _, sent = stream("answered")
    body = json.loads(sent[0].content)
    assert body["stream"] is True and body["messages"] == [{"role": "user", "content": SUNDAY}]


def test_each_piece_of_text_reaches_the_screen_as_it_arrives():
    result, screen, _ = stream("answered")
    assert screen == ["Hello Ada, ", "breakfast on Sunday ", "starts at 7:30 ", "in the river room."]
    assert result == Streamed(
        text="Hello Ada, breakfast on Sunday starts at 7:30 in the river room.",
        finished=True,
        stopped_because="end_turn",
        input_tokens=180,
        output_tokens=21,
        tool_calls=(),
    )


def test_the_output_tokens_come_from_message_delta_not_message_start():
    # message_start says 1 output token so far; message_delta gives the running total at the end.
    assert stream("answered")[0].output_tokens == 21  # type: ignore[union-attr]
    assert stream("cut_off")[0].output_tokens == 400  # type: ignore[union-attr]


def test_the_input_tokens_count_the_cache_and_take_a_later_total():
    assert stream("cached")[0].input_tokens == 12 + 1800  # type: ignore[union-attr]
    assert stream("counted_at_the_end")[0].input_tokens == 190  # type: ignore[union-attr]


def test_a_message_delta_that_repeats_the_counts_keeps_the_cached_tokens():
    # message_delta gives input_tokens 12 and cache_read_input_tokens 1800 again: each replaces its own count.
    assert stream("cached_counted_again")[0].input_tokens == 12 + 1800  # type: ignore[union-attr]


def test_a_tools_input_arrives_in_pieces_is_read_once_whole_and_is_never_shown():
    result, screen, _ = stream("asks_for_tool")
    assert screen == ["Let me check. "]
    assert result.tool_calls == (  # type: ignore[union-attr]
        ToolCall(id="toolu_acme_recorded_02_1", name="breakfast_times", input={"day": "sunday"}),
    )
    assert (result.finished, result.stopped_because) == (False, "tool_use")  # type: ignore[union-attr]


def test_a_reply_cut_off_at_the_limit_is_not_finished_and_keeps_what_was_shown():
    result, screen, _ = stream("cut_off")
    assert screen == ["Hello Ada, breakfast ", "on Sunday is"]
    assert (result.finished, result.stopped_because) == (False, "max_tokens")  # type: ignore[union-attr]


def test_a_stream_without_message_stop_is_not_finished():
    result, _, _ = stream("no_stop")
    assert (result.finished, result.stopped_because) == (False, "end_turn")  # type: ignore[union-attr]


def test_an_error_event_ends_the_stream_and_leaves_the_screen_as_it_was():
    result, screen, sent = stream("overloaded_midway")
    assert (result, screen, len(sent)) == (
        ForAPerson("the stream ended with an error event"),
        ["Hello Ada, ", "breakfast"],
        1,
    )


def test_the_ping_on_the_wire_never_reaches_the_reader():
    # Every recorded stream has a ping after message_start; the SDK drops it.
    assert "ping" not in [event.type for event in events("answered")]


def test_an_event_the_reader_does_not_know_changes_nothing():
    known = events("answered")
    screen: list[str] = []
    ping = SimpleNamespace(type="ping")
    later = SimpleNamespace(type="content_block_delta_v2", index=0, delta=SimpleNamespace(type="text_delta", text="!"))
    result = read_stream([known[0], ping, *known[1:3], later, *known[3:]], screen)
    assert screen == ["Hello Ada, ", "breakfast on Sunday ", "starts at 7:30 ", "in the river room."]
    assert result.text == "Hello Ada, breakfast on Sunday starts at 7:30 in the river room."


def test_no_events_is_an_unfinished_reply_with_nothing_on_screen():
    screen: list[str] = []
    assert read_stream([], screen) == Streamed(
        text="", finished=False, stopped_because="unknown", input_tokens=0, output_tokens=0, tool_calls=()
    )
    assert screen == []
