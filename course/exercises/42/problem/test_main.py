"""Tests for step 4.2. The models are played by recorded streams (recorded.json): no network, no API key, no cost."""

import pytest

from main import (
    Delta,
    End,
    anthropic_events,
    openai_events,
    pieces_from_messages,
    pieces_from_responses,
    show,
)

TEXT = ["Hello Ada, ", "breakfast on Sunday ", "starts at 7:30 ", "in the river room."]


def openai_stream(name: str) -> list:
    return list(pieces_from_responses(openai_events(name)))


def test_a_completed_stream_is_each_delta_then_one_finished_end():
    assert openai_stream("answered") == [*(Delta(text) for text in TEXT), End(True, "completed", 170, 21)]


def test_both_providers_give_the_same_screen_through_one_stream_type():
    screens: dict[str, list[str]] = {"anthropic": [], "openai": []}
    ends = [
        show(pieces_from_messages(anthropic_events("anthropic_answered")), screens["anthropic"]),
        show(pieces_from_responses(openai_events("answered")), screens["openai"]),
    ]
    assert screens["anthropic"] == screens["openai"] == TEXT
    assert [(end.finished, end.output_tokens) for end in ends] == [(True, 21), (True, 21)]


def test_an_error_event_in_an_anthropic_stream_is_one_unfinished_end_with_the_counts_so_far():
    pieces = list(pieces_from_messages(anthropic_events("anthropic_overloaded_midway")))
    assert pieces == [
        Delta("Hello Ada, "),
        Delta("breakfast on Sunday "),
        End(False, "error: overloaded_error", 180, 1),
    ]


def test_an_incomplete_stream_is_not_finished_and_names_its_reason():
    assert openai_stream("cut_off")[-1] == End(False, "incomplete: max_output_tokens", 170, 400)


def test_a_failed_stream_is_never_reported_as_complete():
    pieces = openai_stream("failed_midway")
    assert pieces == [Delta("Hello Ada, "), Delta("breakfast"), End(False, "failed: server_error", 170, 5)]


def test_an_error_event_ends_the_stream_as_not_finished():
    assert openai_stream("error_event") == [Delta("Hello Ada, "), End(False, "error: server_error", 0, 0)]


def test_a_stream_that_runs_out_has_an_end_that_says_so():
    assert openai_stream("no_final_event")[-1] == End(False, "the stream ended without a final event", 0, 0)


def test_exactly_one_end_comes_last():
    for name in ("answered", "cut_off", "failed_midway", "error_event", "no_final_event"):
        pieces = openai_stream(name)
        assert [isinstance(piece, End) for piece in pieces].count(True) == 1 and isinstance(pieces[-1], End), name


def test_other_events_in_the_stream_are_ignored():
    names = [event.type for event in openai_events("answered")]
    assert names[0] == "response.created"
    assert len(openai_stream("answered")) == len(names) - 1


# show, on pieces made in the test.


def test_show_puts_each_delta_on_the_screen_and_returns_the_end():
    screen: list[str] = []
    end = End(False, "failed: server_error", 1, 2)
    assert show([Delta("a"), Delta("b"), end], screen) == end
    assert screen == ["a", "b"]


def test_show_reads_nothing_after_the_end():
    def pieces():
        yield Delta("a")
        yield End(True, "completed", 1, 1)
        raise AssertionError("a piece after the end was read")

    assert show(pieces(), []) == End(True, "completed", 1, 1)


@pytest.mark.parametrize("pieces", [[], [Delta("half")]])
def test_show_without_an_end_is_not_finished(pieces):
    screen: list[str] = []
    assert show(pieces, screen) == End(False, "the stream ended without a final event", 0, 0)
    assert screen == [piece.text for piece in pieces]
