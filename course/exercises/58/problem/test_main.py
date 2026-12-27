"""Tests for step 5.6. The model is played by recorded replies (recorded.json) on a clock of the tests' own: no network,
no API key, no cost."""

import json

import anthropic
import pytest
import structlog
from structlog.testing import capture_logs

from main import DETAIL_CHARACTERS, MODEL, FakeClock, call_fields, logged_draft, recorded_client

GUEST = "Hello, I'm Ada Lovelock in room 214, my card ends 4242. When is breakfast?"


def run(*names: str):
    clock = FakeClock()
    client, sent = recorded_client(clock, *names)
    with capture_logs() as lines:
        try:
            result: object = logged_draft(structlog.get_logger(), client, GUEST, clock, clock.sleep)
        except Exception as error:
            result = error
    return result, lines, sent


def test_an_answered_call_is_one_line_with_the_facts_of_the_call():
    result, lines, _ = run("answered")
    assert isinstance(result, anthropic.types.Message)
    assert lines == [
        {
            "event": "model_call",
            "log_level": "info",
            "provider": "anthropic",
            "model": MODEL,
            "latency_ms": 1235,
            "retries": 0,
            "outcome": "ok",
            "request_id": "req_acme_recorded_01",
            "input_tokens": 96,
            "output_tokens": 14,
            "cached_tokens": 0,
        }
    ]


def test_a_call_that_needed_a_retry_is_still_one_line_with_the_retry_counted_and_the_whole_time():
    _, lines, sent = run("overloaded", "answered_from_cache")
    assert len(sent) == 2 and len(lines) == 1
    line = lines[0]
    assert (line["retries"], line["latency_ms"], line["request_id"]) == (1, 2100, "req_acme_recorded_02")
    assert (line["input_tokens"], line["cached_tokens"], line["output_tokens"]) == (1812, 1800, 20)


def test_a_call_that_failed_is_one_warning_with_the_error_and_the_error_is_raised():
    result, lines, sent = run("overloaded")
    assert isinstance(result, anthropic.OverloadedError) and len(sent) == 3
    (line,) = lines
    assert (line["log_level"], line["outcome"], line["error"], line["retries"]) == (
        "warning",
        "error",
        "OverloadedError",
        2,
    )
    assert line["request_id"] == "req_acme_recorded_03"
    assert "overloaded_error" in line["detail"] and len(line["detail"]) <= DETAIL_CHARACTERS
    assert "input_tokens" not in line


def test_an_error_not_worth_retrying_is_one_line_with_no_retries():
    _, lines, sent = run("unauthorized")
    assert len(sent) == 1 and [(line["error"], line["retries"]) for line in lines] == [("AuthenticationError", 0)]


@pytest.mark.parametrize(
    "names", [("answered",), ("overloaded", "answered_from_cache"), ("overloaded",), ("unauthorized",)]
)
def test_no_line_holds_any_part_of_the_guests_message(names):
    _, lines, sent = run(*names)
    assert GUEST in json.loads(sent[0].content)["messages"][0]["content"]
    logged = json.dumps(lines)
    for words in ("Ada", "Lovelock", "214", "4242", "breakfast"):
        assert words not in logged, words


def test_the_detail_is_cut_to_its_limit():
    error = ValueError("x" * 500)
    assert call_fields(error, 0.0, 1)["detail"] == "x" * DETAIL_CHARACTERS
