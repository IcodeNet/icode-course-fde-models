"""Tests for step 4.4. The models are played by recorded streams (recorded.json): no network, no API key, no cost."""

import pytest

from main import (
    NOTICE,
    Delta,
    Draft,
    End,
    ForAPerson,
    from_anthropic,
    from_openai,
    recorded_anthropic,
    recorded_openai,
    stream_draft,
)

SUNDAY = "Hello, what time does breakfast start on Sunday?"
WHOLE = "Hello Ada, breakfast on Sunday starts at 7:30 in the river room."


def with_anthropic(name: str):
    client, sent = recorded_anthropic(name)
    screen: list[str] = []
    drafts: list[Draft] = []
    return stream_draft(from_anthropic(client, SUNDAY), screen, drafts), screen, drafts, sent


def with_openai(name: str):
    client, sent = recorded_openai(f"openai_{name}")
    screen: list[str] = []
    drafts: list[Draft] = []
    return stream_draft(from_openai(client, SUNDAY), screen, drafts), screen, drafts, sent


@pytest.mark.parametrize("stream", [with_anthropic, with_openai])
def test_a_whole_stream_is_shown_as_it_arrives_and_saved_once_as_a_draft(stream):
    result, screen, drafts, sent = stream("answered")
    assert (result, drafts, len(sent)) == (Draft(WHOLE), [Draft(WHOLE)], 1)
    assert "".join(screen) == WHOLE and NOTICE not in screen


@pytest.mark.parametrize("stream", [with_anthropic, with_openai])
def test_a_stream_that_breaks_keeps_what_was_shown_adds_the_notice_and_saves_nothing(stream):
    result, screen, drafts, _ = stream("breaks_midway")
    assert result == ForAPerson("the stream broke after 31 characters")
    assert screen == ["Hello Ada, ", "breakfast on Sunday ", NOTICE]
    assert drafts == []


@pytest.mark.parametrize("stream", [with_anthropic, with_openai])
def test_a_broken_stream_is_not_sent_again_even_with_the_sdks_retries_on(stream):
    # The recorded clients keep the SDK's default of two retries; the stream had begun, so neither SDK resends it.
    assert len(stream("breaks_midway")[3]) == 1


def test_a_stream_that_breaks_before_any_text_says_so():
    result, screen, drafts, _ = with_anthropic("breaks_before_text")
    assert (result, screen, drafts) == (ForAPerson("the stream broke after 0 characters"), [NOTICE], [])


def test_a_reply_cut_off_at_the_limit_is_not_saved():
    result, screen, drafts, _ = with_anthropic("cut_off")
    assert (result, screen[-1], drafts) == (ForAPerson("the reply did not finish: max_tokens"), NOTICE, [])


def test_a_failed_response_is_not_saved():
    result, screen, drafts, _ = with_openai("failed")
    assert (result, screen, drafts) == (
        ForAPerson("the reply did not finish: failed: server_error"),
        ["Hello Ada, ", NOTICE],
        [],
    )


def test_an_error_event_in_the_stream_is_not_saved_and_is_not_sent_again():
    result, screen, drafts, sent = with_anthropic("overloaded_midway")
    assert result == ForAPerson("the reply did not finish: error: overloaded_error")
    assert (screen, drafts, len(sent)) == (["Hello Ada, ", "breakfast on Sunday ", NOTICE], [], 1)


def test_a_finished_reply_of_only_spaces_is_not_saved():
    result, _, drafts, _ = with_anthropic("only_spaces")
    assert (result, drafts) == (ForAPerson("the reply holds no draft"), [])


# stream_draft on pieces made in the test.


def test_pieces_that_run_out_with_no_end_are_not_saved():
    screen: list[str] = []
    drafts: list[Draft] = []
    assert stream_draft([Delta("Hello")], screen, drafts) == ForAPerson("the reply did not finish: no end")
    assert (screen, drafts) == (["Hello", NOTICE], [])


def test_the_draft_is_the_whole_text_not_the_last_piece():
    drafts: list[Draft] = []
    assert stream_draft([Delta("a"), Delta("b"), End(True, "end_turn", 1, 2)], [], drafts) == Draft("ab")
    assert drafts == [Draft("ab")]
