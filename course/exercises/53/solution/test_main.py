"""Tests for step 5.3. The models are played by recorded replies (recorded.json): no network, no API key, no cost."""

from datetime import datetime, timedelta

import httpx2
import pytest

from main import ANTHROPIC_HEADERS, OPENAI_HEADERS, Limits, read_limits, recorded_headers, wait_before

NOW = datetime.fromisoformat("2027-01-15T07:30:00+00:00")
AT = lambda seconds: NOW + timedelta(seconds=seconds)  # noqa: E731


def limits(name: str) -> Limits:
    names = OPENAI_HEADERS if name.startswith("openai") else ANTHROPIC_HEADERS
    return read_limits(recorded_headers(name), names, NOW)


# read_limits: each provider's headers.


def test_anthropic_headers_give_counts_and_timestamps():
    assert limits("anthropic_plenty") == Limits(48, 39000, AT(20), AT(2))


def test_openai_headers_give_counts_and_times_from_now():
    assert limits("openai_plenty") == Limits(4999, 1999000, NOW + timedelta(milliseconds=12), AT(360))
    assert limits("openai_few_tokens").tokens_reset_at == AT(90)


def test_a_reply_that_says_nothing_has_no_limits():
    assert limits("anthropic_silent") == Limits(None, None, None, None)


def test_values_that_are_not_counts_or_times_are_none():
    assert limits("openai_garbled") == Limits(None, None, None, None)


@pytest.mark.parametrize("value", ["2027-01-15T07:30:05", "999999999999s", "99999999999999m"])
def test_a_reset_with_no_time_zone_or_too_far_off_is_unknown_in_both_fields(value):
    for names in (ANTHROPIC_HEADERS, OPENAI_HEADERS):
        headers = httpx2.Headers({names.requests_reset: value, names.tokens_reset: value, names.requests_left: "0"})
        read = read_limits(headers, names, NOW)
        assert (read.requests_reset_at, read.tokens_reset_at) == (None, None)
        assert wait_before(read, 10, NOW) == 0.0


def test_the_names_come_from_the_settings_passed_in():
    headers = httpx2.Headers({"x-ratelimit-remaining-requests": "7"})
    assert read_limits(headers, ANTHROPIC_HEADERS, NOW).requests_left is None
    assert read_limits(headers, OPENAI_HEADERS, NOW).requests_left == 7


# wait_before: pace the next call.


def test_plenty_left_means_no_wait():
    assert wait_before(limits("anthropic_plenty"), 1500, NOW) == 0
    assert wait_before(limits("openai_plenty"), 1500, NOW) == 0


def test_no_requests_left_waits_until_the_requests_reset():
    assert wait_before(limits("anthropic_last_request"), 1500, NOW) == 12
    assert wait_before(limits("openai_last_request"), 1500, NOW) == 6


def test_too_few_tokens_left_waits_until_the_tokens_reset_not_the_requests():
    assert wait_before(limits("anthropic_few_tokens"), 1500, NOW) == 4
    assert wait_before(limits("openai_few_tokens"), 1500, NOW) == 90


def test_enough_tokens_for_a_smaller_call_means_no_wait():
    assert wait_before(limits("anthropic_few_tokens"), 600, NOW) == 0


def test_both_limits_out_waits_for_the_later_reset():
    assert wait_before(limits("anthropic_both_out"), 1500, NOW) == 9


def test_a_reset_already_past_or_unknown_never_makes_a_negative_wait():
    assert wait_before(Limits(0, None, AT(-5), None), 10, NOW) == 0
    assert wait_before(Limits(0, 0, None, None), 10, NOW) == 0


def test_a_limit_the_reply_did_not_report_never_makes_the_call_wait():
    assert wait_before(Limits(None, 100, AT(10), AT(10)), 50, NOW) == 0
    assert wait_before(Limits(5, None, AT(10), AT(10)), 50, NOW) == 0


@pytest.mark.parametrize("tokens", [0, 1])
def test_exactly_enough_tokens_is_enough(tokens):
    assert wait_before(Limits(5, 100, AT(1), AT(30)), 100 - tokens, NOW) == 0
