"""Tests for step 5.4. The model is played by recorded replies (recorded.json) on a clock of the tests' own: no network,
no API key, no cost, and no real waiting."""

import anthropic
import pytest

from main import (
    ANSWER_SECONDS,
    LEAST_SECONDS,
    PER_ATTEMPT_SECONDS,
    Deadline,
    DeadlineExceeded,
    FakeClock,
    answer_by,
    attempt_timeout,
    recorded_client,
)


def run(seconds: float, *names: str):
    clock = FakeClock()
    client, sent = recorded_client(clock, *names)
    try:
        result: object = answer_by(client, "Hello", Deadline.starting_now(clock, seconds), clock.sleep)
    except Exception as error:
        result = error
    return result, [request.extensions["timeout"]["read"] for request in sent], clock


def test_each_attempt_gets_its_timeout_from_the_time_left():
    result, timeouts, clock = run(ANSWER_SECONDS, "slow_server_error", "slower_server_error", "quick_answer")
    assert isinstance(result, anthropic.types.Message)
    # 0 s: 10 s cap; 8 s later a 500, 1 s wait; 9 s: 11 s left, so 10; 16 s: a 500, 1 s wait; 17 s: 3 s left.
    assert timeouts == [PER_ATTEMPT_SECONDS, PER_ATTEMPT_SECONDS, 3.0]
    assert clock.now == 18.0 <= ANSWER_SECONDS


def test_a_reply_that_never_comes_is_cut_at_the_time_left_and_the_guest_never_waits_past_the_deadline():
    result, timeouts, clock = run(12.0, "hangs")
    assert isinstance(result, DeadlineExceeded)
    assert timeouts == [10.0, 1.0]
    assert clock.now <= 12.0 + 1.0  # the last wait, before the attempt that was never started


def test_no_attempt_is_started_with_too_little_time_left():
    result, timeouts, _ = run(LEAST_SECONDS / 2, "quick_answer")
    assert isinstance(result, DeadlineExceeded) and timeouts == []


def test_the_deadline_is_never_retried():
    result, timeouts, clock = run(9.5, "slow_server_error", "quick_answer")
    # 9.5 s left, so 9.5; 8 s: a 500; 9 s after the wait, 0.5 s left: too little, so it stops, and does not wait again.
    assert isinstance(result, DeadlineExceeded)
    assert (timeouts, clock.slept) == ([9.5], [1.0])


def test_an_error_not_worth_retrying_stops_at_once():
    result, timeouts, _ = run(ANSWER_SECONDS, "quick_unauthorized")
    assert isinstance(result, anthropic.AuthenticationError) and len(timeouts) == 1


def test_the_attempts_still_stop_at_three_within_a_long_deadline():
    result, timeouts, _ = run(600.0, "slow_server_error")
    assert isinstance(result, anthropic.InternalServerError) and len(timeouts) == 3


def test_the_sdk_does_not_retry_inside_an_attempt():
    _, timeouts, _ = run(ANSWER_SECONDS, "quick_unauthorized")
    assert len(timeouts) == 1
    result, timeouts, _ = run(12.0, "hangs")
    assert len(timeouts) == 2  # two attempts of ours; none of the SDK's


# attempt_timeout on its own.


@pytest.mark.parametrize(("left", "timeout"), [(25.0, 10.0), (10.0, 10.0), (4.5, 4.5), (1.0, 1.0)])
def test_attempt_timeout_is_the_cap_or_the_time_left(left, timeout):
    clock = FakeClock(now=100.0)
    assert attempt_timeout(Deadline(clock, 100.0 + left)) == timeout


@pytest.mark.parametrize("left", [0.99, 0.0, -3.0])
def test_attempt_timeout_refuses_too_little_time(left):
    clock = FakeClock()
    with pytest.raises(DeadlineExceeded):
        attempt_timeout(Deadline(clock, left))
