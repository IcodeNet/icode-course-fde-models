"""Tests for step 5.6. The model is played by recorded replies (recorded.json) on a clock of the tests' own: no network,
no API key, no cost."""

import json

import anthropic
import httpx2
import pytest
import structlog
from structlog.testing import capture_logs

from main import KNOWN_CODES, MODEL, FakeClock, call_fields, logged_draft, recorded_client, worth_retrying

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
    assert line == {
        "event": "model_call",
        "log_level": "warning",
        "provider": "anthropic",
        "model": MODEL,
        "latency_ms": 2900,
        "retries": 2,
        "outcome": "error",
        "request_id": "req_acme_recorded_03",
        "error": "OverloadedError",
        "status_code": 529,
        "error_code": "overloaded_error",
    }


def test_an_error_not_worth_retrying_is_one_line_with_no_retries():
    _, lines, sent = run("unauthorized")
    assert len(sent) == 1 and [(line["error"], line["retries"]) for line in lines] == [("AuthenticationError", 0)]


@pytest.mark.parametrize(
    "names",
    [
        ("answered",),
        ("overloaded", "answered_from_cache"),
        ("overloaded",),
        ("unauthorized",),
        ("echoes_the_guest",),
        ("strange_code",),
    ],
)
def test_no_line_holds_any_part_of_the_guests_message(names):
    _, lines, sent = run(*names)
    assert GUEST in json.loads(sent[0].content)["messages"][0]["content"]
    logged = json.dumps(lines)
    for words in ("Ada", "Lovelock", "214", "4242", "breakfast"):
        assert words not in logged, words


def test_an_error_that_quotes_the_guest_back_is_logged_by_its_fixed_fields_only():
    result, lines, _ = run("echoes_the_guest")
    assert isinstance(result, anthropic.BadRequestError) and "Lovelock" in str(result)  # the message quotes the guest
    (line,) = lines
    assert (line["error"], line["status_code"], line["error_code"]) == ("BadRequestError", 400, "invalid_request_error")
    assert "Lovelock" not in json.dumps(lines)


def test_an_error_that_is_not_an_error_status_has_no_status_or_code():
    fields = call_fields(ValueError("Ada Lovelock, room 214"), 0.0, 1)
    assert (fields["error"], fields["status_code"], fields["error_code"]) == ("ValueError", None, None)
    assert "Lovelock" not in json.dumps(fields)


def test_an_error_code_the_sdk_does_not_name_is_logged_as_other():
    _, lines, _ = run("strange_code")
    assert [line["error_code"] for line in lines] == ["other"]
    assert {"invalid_request_error", "overloaded_error", "api_error"} <= KNOWN_CODES


@pytest.mark.parametrize("status", [500, 502, 503, 504, 529])
def test_the_given_rule_retries_every_server_error(status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request)
    assert worth_retrying(anthropic.InternalServerError("Recorded.", response=response, body=None))


@pytest.mark.parametrize("code", [["api_error"], {"type": "api_error"}, 529, None, ""])
def test_an_error_code_that_is_not_a_string_is_other(code):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": code, "message": "Recorded."}}
    error = anthropic.BadRequestError("Recorded.", response=httpx2.Response(400, request=request), body=body)
    try:
        code_logged = call_fields(error, 0.0, 1)["error_code"]
    except TypeError:
        pytest.fail(f"an error code of {code!r} crashed the log line")
    assert code_logged == "other"
