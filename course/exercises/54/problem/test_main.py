"""Tests for step 5.4. The model is played by recorded replies (recorded.json): no network, no API key and no cost.

The waits are real but scaled down (SCALE), and every time below is given at full size: 20 means 20 seconds of the
front desk's, which take one real second here. TOLERANCE allows for the computer's own small delays.
"""

import asyncio
import time
from dataclasses import dataclass

import anthropic
import httpx2
import pytest

from main import (
    SCALE,
    Deadline,
    DeadlineExceeded,
    Policy,
    answer_by,
    attempt_timeout,
    recorded_client,
    wait_before_retry,
    worth_retrying,
)

SCALED = Policy().scaled(SCALE)
TOLERANCE = 1.0


@dataclass
class Run:
    result: object
    timeouts: list[float]
    slept: list[float]
    took: float


def run(seconds: float, *names: str, policy: Policy = SCALED) -> Run:
    client, sent = recorded_client(*names)
    slept: list[float] = []

    async def sleep(wait: float) -> None:
        slept.append(wait / SCALE)
        await asyncio.sleep(wait)

    async def answer() -> anthropic.types.Message:
        return await answer_by(client, "Hello", Deadline.starting_now(seconds * SCALE), policy, sleep)

    started = time.monotonic()
    try:
        result: object = asyncio.run(answer())
    except Exception as error:
        result = error
    took = (time.monotonic() - started) / SCALE
    return Run(result, [request.extensions["timeout"]["read"] / SCALE for request in sent], slept, took)


def test_each_attempt_gets_its_time_from_the_time_left():
    done = run(20, "slow_server_error", "slower_server_error", "quick_answer")
    assert isinstance(done.result, anthropic.types.Message)
    # 0 s: 10 s cap; 8 s later a 500, 1 s wait; 9 s: 11 s left, so 10; 16 s: a 500, 1 s wait; 17 s: 3 s left.
    assert done.timeouts == pytest.approx([10, 10, 3], abs=TOLERANCE)
    assert done.took <= 20


def test_a_reply_that_never_comes_is_cut_at_the_time_left_and_the_guest_never_waits_past_the_deadline():
    done = run(14, "hangs")
    # It would take 30 s. 10 s: cut; 1 s wait; 11 s: 3 s left, so 3; 14 s: cut, and too little is left.
    assert isinstance(done.result, DeadlineExceeded)
    assert done.timeouts == pytest.approx([10, 3], abs=TOLERANCE)
    assert done.took <= 14 + TOLERANCE


def test_a_reply_whose_bytes_keep_coming_is_cut_at_the_deadline_too():
    # Its body comes in ten pieces, 2 s apart: each wait is under the SDK's timeout, but the whole reply takes 21 s.
    done = run(20, "dribbles")
    assert isinstance(done.result, DeadlineExceeded)
    assert done.timeouts == pytest.approx([10, 9], abs=TOLERANCE)
    assert done.took <= 20 + TOLERANCE


def test_no_attempt_is_started_with_too_little_time_left():
    done = run(0.5, "quick_answer")
    assert isinstance(done.result, DeadlineExceeded) and done.timeouts == []


def test_the_deadline_is_never_retried():
    done = run(9.5, "slow_server_error", "quick_answer")
    # 9.5 s left, so 9.5; 8 s: a 500; 9 s after the wait, 0.5 s left: too little, so it stops, and does not wait again.
    assert isinstance(done.result, DeadlineExceeded)
    assert done.timeouts == pytest.approx([9.5], abs=TOLERANCE)
    assert done.slept == pytest.approx([1], abs=TOLERANCE)


def test_the_wait_before_a_retry_never_runs_past_the_deadline():
    done = run(8.3, "slow_server_error", "quick_answer")
    # 8 s: a 500, with 0.3 s left: the wait is 0.3 s, not 1 s, and then too little is left.
    assert isinstance(done.result, DeadlineExceeded)
    assert len(done.slept) == 1 and done.slept[0] < 0.6
    assert done.took <= 8.3 + TOLERANCE


def test_an_error_not_worth_retrying_stops_at_once():
    done = run(20, "quick_unauthorized")
    assert isinstance(done.result, anthropic.AuthenticationError) and len(done.timeouts) == 1


def test_the_attempts_still_stop_at_three_within_a_long_deadline():
    done = run(600, "quick_server_error")
    assert isinstance(done.result, anthropic.InternalServerError) and len(done.timeouts) == 3


def test_the_sdk_does_not_retry_inside_an_attempt():
    # Attempts long enough for the SDK's own retries, if it made any: three requests in all, one per attempt.
    done = run(600, "quick_server_error", policy=Policy(answer_seconds=600, per_attempt_seconds=600).scaled(SCALE))
    assert isinstance(done.result, anthropic.InternalServerError) and len(done.timeouts) == 3


# attempt_timeout and wait_before_retry on their own, on a clock that stands still.


def at(left: float) -> Deadline:
    return Deadline(lambda: 100.0, 100.0 + left)


@pytest.mark.parametrize(("left", "timeout"), [(25.0, 10.0), (10.0, 10.0), (4.5, 4.5), (1.0, 1.0)])
def test_attempt_timeout_is_the_cap_or_the_time_left(left, timeout):
    assert attempt_timeout(at(left), Policy()) == pytest.approx(timeout)


@pytest.mark.parametrize("left", [0.99, 0.0, -3.0])
def test_attempt_timeout_refuses_too_little_time(left):
    with pytest.raises(DeadlineExceeded):
        attempt_timeout(at(left), Policy())


@pytest.mark.parametrize(("left", "wait"), [(5.0, 1.0), (1.0, 1.0), (0.3, 0.3), (0.0, 0.0), (-2.0, 0.0)])
def test_wait_before_retry_is_the_wait_or_the_time_left(left, wait):
    assert wait_before_retry(at(left), Policy()) == pytest.approx(wait)


@pytest.mark.parametrize("status", [500, 502, 503, 504, 529])
def test_the_given_rule_retries_every_server_error(status):
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    assert worth_retrying(anthropic.InternalServerError("Recorded.", response=response, body=None))
