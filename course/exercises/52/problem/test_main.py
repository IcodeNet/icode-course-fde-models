"""Tests for step 5.2. The models are played by recorded replies (recorded.json): no network, no API key, no cost."""

import anthropic
import pytest
from pydantic import BaseModel, ValidationError

from main import ATTEMPTS, draft, one_layer, recorded_anthropic, recorded_openai, with_retries, worth_retrying


def error_from(name: str) -> BaseException:
    client, _ = recorded_anthropic(name)
    try:
        one_layer(client).messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    except Exception as error:
        return error
    raise AssertionError("no error raised")


def openai_error(name: str) -> BaseException:
    try:
        recorded_openai(name).responses.create(model="m", input="Hi")
    except Exception as error:
        return error
    raise AssertionError("no error raised")


# worth_retrying: each error by name.


@pytest.mark.parametrize(
    ("name", "error_class"),
    [
        ("request_timeout", anthropic.RequestTimeoutError),
        ("conflict", anthropic.ConflictError),
        ("rate_limited", anthropic.RateLimitError),
        ("server_error", anthropic.InternalServerError),
        ("bad_gateway", anthropic.InternalServerError),
        ("unavailable", anthropic.ServiceUnavailableError),
        ("gateway_timeout", anthropic.GatewayTimeoutError),
        ("overloaded", anthropic.OverloadedError),
        ("refused", anthropic.APIConnectionError),
    ],
)
def test_these_are_worth_another_try(name, error_class):
    error = error_from(name)
    assert isinstance(error, error_class) and worth_retrying(error)


@pytest.mark.parametrize(
    ("name", "error_class"),
    [
        ("bad_request", anthropic.BadRequestError),
        ("unauthorized", anthropic.AuthenticationError),
        ("forbidden", anthropic.PermissionDeniedError),
        ("not_found", anthropic.NotFoundError),
        ("too_large", anthropic.ContentTooLargeError),
    ],
)
def test_these_fail_the_same_way_every_time(name, error_class):
    error = error_from(name)
    assert isinstance(error, error_class) and not worth_retrying(error)


def test_a_timeout_is_worth_another_try():
    assert worth_retrying(anthropic.APITimeoutError(request=error_from("refused").request))  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("name", "expected"), [("openai_unauthorized", False), ("openai_rate_limited", True), ("openai_server_error", True)]
)
def test_the_same_rules_hold_for_the_openai_sdk(name, expected):
    assert worth_retrying(openai_error(name)) is expected


def test_an_error_of_our_own_is_not_retried():
    class Triage(BaseModel):
        urgent: bool

    with pytest.raises(ValidationError) as raised:
        Triage.model_validate({"urgent": "maybe"})
    assert worth_retrying(raised.value) is False
    assert worth_retrying(ValueError("no")) is False


# One layer of retries.


def run(*names: str):
    client, sent = recorded_anthropic(*names)
    waits: list[float] = []
    try:
        result: object = draft(client, "Hello", waits.append)
    except Exception as error:
        result = error
    return result, len(sent), waits


def test_one_retryable_failure_then_an_answer():
    result, requests, waits = run("overloaded", "answered")
    assert isinstance(result, anthropic.types.Message) and requests == 2 and len(waits) == 1


def test_a_failure_that_keeps_happening_is_tried_attempts_times_in_all_and_the_last_error_is_raised():
    result, requests, waits = run("server_error")
    assert isinstance(result, anthropic.InternalServerError)
    assert (requests, len(waits)) == (ATTEMPTS, ATTEMPTS - 1)


@pytest.mark.parametrize("name", ["unauthorized", "bad_request", "not_found"])
def test_an_error_not_worth_retrying_is_raised_at_once(name):
    result, requests, waits = run(name)
    assert isinstance(result, anthropic.APIStatusError) and (requests, waits) == (1, [])


def test_the_sdks_own_retries_are_off_so_one_attempt_is_one_request():
    client, _ = recorded_anthropic("answered")
    assert (client.max_retries, one_layer(client).max_retries) == (2, 0)


def test_the_waits_grow_and_stay_short():
    _, _, waits = run("server_error")
    assert 0.5 <= waits[0] <= 1.0 and 1.0 <= waits[1] <= 1.5


def test_with_retries_returns_what_the_call_returns():
    calls: list[int] = []

    def flaky() -> str:
        calls.append(1)
        if len(calls) == 1:
            raise error_from("rate_limited")
        return "done"

    assert with_retries(flaky, lambda seconds: None) == "done"
    assert len(calls) == 2
