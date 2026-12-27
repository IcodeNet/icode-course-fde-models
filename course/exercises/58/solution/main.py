"""Step 5.6: one structured log line for every model call, with structlog, and no guest text in it.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, and a clock of the tests' own stands in for time. No network, no API key and no money. Run it with
`python main.py`.
"""

import json
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import structlog
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_fixed

PROVIDER = "anthropic"
MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300
RECORDED = Path(__file__).with_name("recorded.json")
ATTEMPTS = 3
# Step 5.2's rule: retry these statuses, and any status of 500 or more.
RETRYABLE = frozenset({408, 409, 429})
# Every error type the pinned SDK names (anthropic 2.25.0's `ErrorType`): the only codes a log line may hold.
KNOWN_CODES = frozenset(typing.get_args(anthropic.types.shared.ErrorType))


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


def recorded_client(clock: FakeClock, *names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client with no retries of its own, whose replies take the time recorded.json gives them. Given."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = recorded[names[min(len(sent), len(names)) - 1]]
        clock.now += reply["takes"]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    transport = httpx2.MockTransport(replay)
    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=transport), max_retries=0
    )
    return client, sent


def worth_retrying(error: BaseException) -> bool:
    """Step 5.2's rule, for the Anthropic SDK. Given: nothing to write."""
    if isinstance(error, anthropic.APIConnectionError):
        return True
    return isinstance(error, anthropic.APIStatusError) and (error.status_code in RETRYABLE or error.status_code >= 500)


def error_code(error: BaseException) -> str | None:
    """The `type` of the error in an Anthropic error body, such as "overloaded_error", read as step 4.2 reads it, but
    only when it is one of KNOWN_CODES; "other" for anything else, a missing type included; and None for an error
    that is not an error status. Given: nothing to write.

    Only this fixed code is logged, never the error's message: both SDKs build str(error) from the reply's body, and
    a body can quote the request back, guest's words and all. Keeping to the SDK's own list makes the field safe by
    construction, whatever a body holds.
    """
    if not isinstance(error, anthropic.APIStatusError):
        return None
    body = error.body
    code = body["error"].get("type") if isinstance(body, dict) and isinstance(body.get("error"), dict) else None
    return code if isinstance(code, str) and code in KNOWN_CODES else "other"


def call_fields(
    result: anthropic.types.Message | BaseException, latency_seconds: float, attempts: int
) -> dict[str, Any]:
    """The fields of the one log line for one model call, retries and all. Only facts about the call: no guest text.

    Always: "provider" (PROVIDER), "model" (MODEL), "latency_ms" (the latency in whole milliseconds, rounded),
    "retries" (attempts - 1) and "outcome" ("ok" or "error").
    For a Message: "request_id" (its `_request_id`, or None), "input_tokens" (input_tokens plus both cache counts, as
    in step 1.1), "output_tokens", and "cached_tokens" (cache_read_input_tokens, or 0).
    For an error: "request_id" (the error's `request_id` when it has one, otherwise None), "error" (the error's class
    name), "status_code" (its `status_code` when it has one, otherwise None) and "error_code" (error_code(error)).
    Never str(error): its message can repeat the guest's words.
    """
    fields: dict[str, Any] = {
        "provider": PROVIDER,
        "model": MODEL,
        "latency_ms": round(latency_seconds * 1000),
        "retries": attempts - 1,
    }
    if isinstance(result, BaseException):
        return {
            **fields,
            "outcome": "error",
            "request_id": getattr(result, "request_id", None),
            "error": type(result).__name__,
            "status_code": getattr(result, "status_code", None),
            "error_code": error_code(result),
        }
    usage = result.usage
    cached = usage.cache_read_input_tokens or 0
    return {
        **fields,
        "outcome": "ok",
        "request_id": getattr(result, "_request_id", None),
        "input_tokens": usage.input_tokens + (usage.cache_creation_input_tokens or 0) + cached,
        "output_tokens": usage.output_tokens,
        "cached_tokens": cached,
    }


def logged_draft(
    log: Any, client: anthropic.Anthropic, text: str, clock: Callable[[], float], sleep: Callable[[float], None]
) -> anthropic.types.Message:
    """One draft, with step 5.2's retries, and exactly one log line for the whole call, however many attempts it took.

    Count the attempts yourself, and time the call on `clock` from before the first attempt to after the last. Then
    write one line, the event "model_call" with call_fields: `log.info` when it answered, `log.warning` when it
    failed, and raise the last error again. Retry with tenacity: `retry_if_exception(worth_retrying)`,
    `stop_after_attempt(ATTEMPTS)`, `wait_fixed(1)`, the `sleep` given and `reraise=True`.
    """
    attempts = 0

    def attempt() -> anthropic.types.Message:
        nonlocal attempts
        attempts += 1
        return client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}])

    retrying = Retrying(
        retry=retry_if_exception(worth_retrying),
        stop=stop_after_attempt(ATTEMPTS),
        wait=wait_fixed(1),
        sleep=sleep,
        reraise=True,
    )
    started = clock()
    try:
        message = retrying(attempt)
    except Exception as error:
        log.warning("model_call", **call_fields(error, clock() - started, attempts))
        raise
    log.info("model_call", **call_fields(message, clock() - started, attempts))
    return message


if __name__ == "__main__":
    clock = FakeClock()
    client, _ = recorded_client(clock, "overloaded", "answered_from_cache")
    logged_draft(structlog.get_logger(), client, "Hello, I'm Ada in room 214. When is breakfast?", clock, clock.sleep)
