"""Step 5.4: one deadline for the whole answer, with each attempt's timeout taken from the time that is left.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, and a clock of its own stands in for time, so nothing waits. No network, no API key and no money. Run
it with `python main.py`.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import anthropic
import httpx2
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_fixed

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300
RECORDED = Path(__file__).with_name("recorded.json")
# How long the front desk waits for a draft in all, the most one attempt may take, and the least time worth starting
# an attempt with. Three attempts at most, one second apart (step 5.2's rules).
ANSWER_SECONDS = 20.0
PER_ATTEMPT_SECONDS = 10.0
LEAST_SECONDS = 1.0
ATTEMPTS = 3
WAIT_SECONDS = 1.0
RETRYABLE = frozenset({408, 409, 429, 500, 529})


@dataclass
class FakeClock:
    """The time, in seconds, as the tests decide it: each recorded reply moves it on by how long it took. Given."""

    now: float = 0.0
    slept: list[float] = field(default_factory=list)

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@dataclass(frozen=True)
class Deadline:
    """The moment the whole answer must be done by, on a clock. Given: nothing to write."""

    clock: Callable[[], float]
    ends_at: float

    @classmethod
    def starting_now(cls, clock: Callable[[], float], seconds: float) -> "Deadline":
        return cls(clock, clock() + seconds)

    def left(self) -> float:
        return self.ends_at - self.clock()


class DeadlineExceeded(Exception):
    """Too little time is left to start another attempt: the message goes to a person."""


def recorded_client(clock: FakeClock, *names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client whose replies take the time recorded.json gives them, on `clock`. Given: nothing to write.

    A reply that takes longer than the request's read timeout never arrives: the clock moves on by the timeout, and
    httpx2 raises ReadTimeout, which the SDK turns into APITimeoutError. The last reply answers any later request.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = recorded[names[min(len(sent), len(names)) - 1]]
        timeout = request.extensions["timeout"]["read"]
        if reply["takes"] > timeout:
            clock.now += timeout
            raise httpx2.ReadTimeout("the reply did not come in time", request=request)
        clock.now += reply["takes"]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    transport = httpx2.MockTransport(replay)
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=httpx2.Client(transport=transport)), sent


def worth_retrying(error: BaseException) -> bool:
    """Step 5.2's rule, for the Anthropic SDK: a connection error or timeout, or a status in RETRYABLE. Given."""
    if isinstance(error, anthropic.APIConnectionError):
        return True
    return isinstance(error, anthropic.APIStatusError) and error.status_code in RETRYABLE


def attempt_timeout(deadline: Deadline, cap: float = PER_ATTEMPT_SECONDS) -> float:
    """The timeout for the next attempt: `cap`, or the time left before the deadline if that is less.

    When less than LEAST_SECONDS is left, raise DeadlineExceeded("too little time left for another attempt"): an
    attempt that cannot finish is not worth starting.
    """
    left = deadline.left()
    if left < LEAST_SECONDS:
        raise DeadlineExceeded("too little time left for another attempt")
    return min(cap, left)


def answer_by(
    client: anthropic.Anthropic, text: str, deadline: Deadline, sleep: Callable[[float], None]
) -> anthropic.types.Message:
    """A draft within the deadline: step 5.2's retries, each attempt with its own timeout from the time left.

    Each attempt asks attempt_timeout for its timeout first (so DeadlineExceeded stops everything, and is never
    retried), then makes one request with `client.with_options(timeout=<that timeout>, max_retries=0)`. Retry with
    tenacity: `retry_if_exception(worth_retrying)`, `stop_after_attempt(ATTEMPTS)`, `wait_fixed(WAIT_SECONDS)`, the
    `sleep` given and `reraise=True`.
    """

    def attempt() -> anthropic.types.Message:
        timeout = attempt_timeout(deadline)
        return client.with_options(timeout=timeout, max_retries=0).messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}]
        )

    retrying = Retrying(
        retry=retry_if_exception(worth_retrying),
        stop=stop_after_attempt(ATTEMPTS),
        wait=wait_fixed(WAIT_SECONDS),
        sleep=sleep,
        reraise=True,
    )
    return retrying(attempt)


if __name__ == "__main__":
    clock = FakeClock()
    client, sent = recorded_client(clock, "slow_server_error", "slower_server_error", "quick_answer")
    message = answer_by(client, "Hello", Deadline.starting_now(clock, ANSWER_SECONDS), clock.sleep)
    timeouts = [request.extensions["timeout"]["read"] for request in sent]
    print(f"Answered at {clock.now} seconds, after {len(sent)} attempts with timeouts {timeouts}: {message.content[0]}")
