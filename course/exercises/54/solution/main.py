"""Step 5.4: one deadline for the whole answer, with each attempt limited, in all, to the time that is left.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport. The waits are real, but scaled down (SCALE), so the whole run takes about a second. No network, no API
key and no money. Run it with `python main.py`.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import anthropic
import httpx2
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception, stop_after_attempt

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300
RECORDED = Path(__file__).with_name("recorded.json")
# Step 5.2's rule: retry these statuses, and any status of 500 or more.
RETRYABLE = frozenset({408, 409, 429})
# The demo and the tests run every time at a twentieth of its size: 20 seconds take one.
SCALE = 0.05


@dataclass(frozen=True)
class Policy:
    """How long the front desk waits for a draft in all, the most one attempt may take, the least time worth starting
    an attempt with, the wait before a retry, and the most attempts (step 5.2's rules). Seconds. Given.
    """

    answer_seconds: float = 20.0
    per_attempt_seconds: float = 10.0
    least_seconds: float = 1.0
    wait_seconds: float = 1.0
    attempts: int = 3

    def scaled(self, factor: float) -> "Policy":
        """The same policy with every time multiplied by `factor`."""
        return Policy(
            self.answer_seconds * factor,
            self.per_attempt_seconds * factor,
            self.least_seconds * factor,
            self.wait_seconds * factor,
            self.attempts,
        )


@dataclass(frozen=True)
class Deadline:
    """The moment the whole answer must be done by, on a clock (time.monotonic, the clock asyncio uses). Given."""

    clock: Callable[[], float]
    ends_at: float

    @classmethod
    def starting_now(cls, seconds: float, clock: Callable[[], float] = time.monotonic) -> "Deadline":
        return cls(clock, clock() + seconds)

    def left(self) -> float:
        return self.ends_at - self.clock()


class DeadlineExceeded(Exception):
    """Too little time is left to start another attempt: the message goes to a person."""


async def _arrives_after(seconds: float, request: httpx2.Request) -> None:
    """Wait as httpx2 does for the next bytes: past the request's read timeout, raise ReadTimeout. Given."""
    read = request.extensions["timeout"]["read"]
    if read is not None and seconds > read:
        await asyncio.sleep(read)
        raise httpx2.ReadTimeout("no bytes came within the read timeout", request=request)
    await asyncio.sleep(seconds)


@cache
def _warm_up() -> None:
    """Read a recorded answer and a recorded error, once. Given. The SDK builds its types the first time it reads
    each, and that holds the event loop for a few hundredths of a second that no timeout can cut; at SCALE that would
    look like a second or two.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    for name in ("quick_server_error", "quick_answer"):
        reply = recorded[name]
        response = httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])
        http_client = httpx2.Client(transport=httpx2.MockTransport(lambda _, response=response: response))
        client = anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0)
        try:
            client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": "Hello"}])
        except anthropic.APIStatusError:
            pass


def recorded_client(*names: str, scale: float = SCALE) -> tuple[anthropic.AsyncAnthropic, list[httpx2.Request]]:
    """An async Anthropic client whose replies take the time recorded.json gives them, times `scale`. Given.

    Each reply's headers come after `takes` seconds. A reply with `pieces` sends its body in that many pieces, `gap`
    seconds apart. Like httpx2, the client gives up on a wait for bytes longer than the request's read timeout, but
    not on a reply whose bytes keep coming. The last reply answers any later request.
    """
    _warm_up()
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    async def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = recorded[names[min(len(sent), len(names)) - 1]]
        await _arrives_after(reply["takes"] * scale, request)
        body = json.dumps(reply["body"]).encode()
        pieces = reply.get("pieces", 1)
        if pieces == 1:
            return httpx2.Response(reply["status"], headers=reply["headers"], content=body)
        size = -(-len(body) // pieces)

        async def dribble() -> AsyncIterator[bytes]:
            for start in range(0, len(body), size):
                await _arrives_after(reply["gap"] * scale, request)
                yield body[start : start + size]

        return httpx2.Response(reply["status"], headers=reply["headers"], content=dribble())

    transport = httpx2.MockTransport(replay)
    client = anthropic.AsyncAnthropic(api_key="test-key-not-real", http_client=httpx2.AsyncClient(transport=transport))
    return client, sent


def worth_retrying(error: BaseException) -> bool:
    """Step 5.2's rule, for the Anthropic SDK, and an attempt that ran out of its time (TimeoutError). Given."""
    if isinstance(error, (anthropic.APIConnectionError, TimeoutError)):
        return True
    return isinstance(error, anthropic.APIStatusError) and (error.status_code in RETRYABLE or error.status_code >= 500)


def attempt_timeout(deadline: Deadline, policy: Policy) -> float:
    """The time the next attempt may take in all: the policy's per-attempt cap, or the time left if that is less.

    When less than `policy.least_seconds` is left, raise DeadlineExceeded("too little time left for another
    attempt"): an attempt that cannot finish is not worth starting.
    """
    left = deadline.left()
    if left < policy.least_seconds:
        raise DeadlineExceeded("too little time left for another attempt")
    return min(policy.per_attempt_seconds, left)


def wait_before_retry(deadline: Deadline, policy: Policy) -> float:
    """The wait before the next attempt: the policy's wait, or the time left if that is less (never below 0)."""
    return min(policy.wait_seconds, max(deadline.left(), 0.0))


async def answer_by(
    client: anthropic.AsyncAnthropic,
    text: str,
    deadline: Deadline,
    policy: Policy,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> anthropic.types.Message:
    """A draft within the deadline: step 5.2's retries, each attempt limited in all to its time from attempt_timeout.

    Each attempt asks attempt_timeout for its time first (so DeadlineExceeded stops everything, and is never
    retried). Then it makes one request with `client.with_options(timeout=<that time>, max_retries=0)`, inside
    `async with asyncio.timeout(<that time>)`: the SDK's timeout limits each wait for bytes, and asyncio.timeout
    limits the whole attempt. Retry with tenacity's AsyncRetrying: `retry_if_exception(worth_retrying)`,
    `stop_after_attempt(policy.attempts)`, a wait of wait_before_retry, the `sleep` given and `reraise=True`.
    """

    async def attempt() -> anthropic.types.Message:
        timeout = attempt_timeout(deadline, policy)
        async with asyncio.timeout(timeout):
            return await client.with_options(timeout=timeout, max_retries=0).messages.create(
                model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}]
            )

    def wait(_: RetryCallState) -> float:
        return wait_before_retry(deadline, policy)

    retrying = AsyncRetrying(
        retry=retry_if_exception(worth_retrying),
        stop=stop_after_attempt(policy.attempts),
        wait=wait,
        sleep=sleep,
        reraise=True,
    )
    return await retrying(attempt)


async def main() -> None:
    policy = Policy().scaled(SCALE)
    client, sent = recorded_client("slow_server_error", "slower_server_error", "quick_answer")
    started = time.monotonic()
    message = await answer_by(client, "Hello", Deadline.starting_now(policy.answer_seconds), policy)
    took = (time.monotonic() - started) / SCALE
    timeouts = [round(request.extensions["timeout"]["read"] / SCALE, 1) for request in sent]
    print(f"Answered after {took:.1f} seconds and {len(sent)} attempts, with timeouts {timeouts}: {message.content[0]}")


if __name__ == "__main__":
    asyncio.run(main())
