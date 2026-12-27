"""Step 5.3: pacing calls with the rate-limit headers of each reply, before a 429 arrives.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play the models with the replies saved in recorded.json, through httpx2's
MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import anthropic
import httpx2
import openai

RECORDED = Path(__file__).with_name("recorded.json")


@dataclass(frozen=True)
class HeaderNames:
    """Where one provider's replies say how much of a rate limit is left, and when it resets.

    The names are settings, not code: the ones below are the course plan's, and the providers' own rate-limit pages
    are the place to check them (this step's lesson says why they are not checked here).
    """

    requests_left: str
    tokens_left: str
    requests_reset: str
    tokens_reset: str


ANTHROPIC_HEADERS = HeaderNames(
    requests_left="anthropic-ratelimit-requests-remaining",
    tokens_left="anthropic-ratelimit-tokens-remaining",
    requests_reset="anthropic-ratelimit-requests-reset",
    tokens_reset="anthropic-ratelimit-tokens-reset",
)
OPENAI_HEADERS = HeaderNames(
    requests_left="x-ratelimit-remaining-requests",
    tokens_left="x-ratelimit-remaining-tokens",
    requests_reset="x-ratelimit-reset-requests",
    tokens_reset="x-ratelimit-reset-tokens",
)


@dataclass(frozen=True)
class Limits:
    """What is left of a rate limit after one reply, and when each part resets. None where the reply did not say."""

    requests_left: int | None
    tokens_left: int | None
    requests_reset_at: datetime | None
    tokens_reset_at: datetime | None


def reset_time(value: str | None, now: datetime) -> datetime | None:
    """When a limit resets, from a header value. Given: nothing to write.

    Two forms are read: a timestamp with its time zone, such as 2027-01-15T07:30:05Z, and a time from now such as
    120ms, 6s or 1m30s. Anything else is None: a timestamp with no time zone (it cannot be compared with `now`), and a
    time from now too far off for a datetime.
    """
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass
    else:
        return stamp if stamp.tzinfo is not None else None
    parts = re.fullmatch(r"(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?(?:(\d+)ms)?", value)
    if parts is None or not any(parts.groups()):
        return None
    minutes, seconds, millis = parts.groups()
    try:
        return now + timedelta(minutes=int(minutes or 0), seconds=float(seconds or 0), milliseconds=int(millis or 0))
    except OverflowError:
        return None


def read_limits(headers: httpx2.Headers, names: HeaderNames, now: datetime) -> Limits:
    """What is left, read from one reply's headers with one provider's names.

    A count that is missing or not a whole number is None. Each reset goes through reset_time with `now`.
    """

    def count(name: str) -> int | None:
        value = headers.get(name)
        return int(value) if value is not None and value.isdigit() else None

    return Limits(
        requests_left=count(names.requests_left),
        tokens_left=count(names.tokens_left),
        requests_reset_at=reset_time(headers.get(names.requests_reset), now),
        tokens_reset_at=reset_time(headers.get(names.tokens_reset), now),
    )


def wait_before(limits: Limits, tokens_needed: int, now: datetime) -> float:
    """How many seconds to wait before the next call, so that it does not meet a 429.

    - No requests left (0): wait until the requests reset.
    - Fewer tokens left than `tokens_needed`: wait until the tokens reset.
    - Both: the later of the two.
    - Otherwise, or when the reset that would be needed is unknown or already past: 0.
    A limit the reply did not report (None) never makes the call wait.
    """
    waits = [0.0]
    if limits.requests_left == 0 and limits.requests_reset_at is not None:
        waits.append((limits.requests_reset_at - now).total_seconds())
    if limits.tokens_left is not None and limits.tokens_left < tokens_needed and limits.tokens_reset_at is not None:
        waits.append((limits.tokens_reset_at - now).total_seconds())
    return max(waits)


def recorded_headers(name: str) -> httpx2.Headers:
    """The headers of one recorded reply, as the SDK received them, through the real client. Given."""
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, headers=reply["headers"], json=reply["body"]))
    if reply["body"].get("object") == "response":
        client = openai.OpenAI(
            api_key="test-key-not-real", http_client=httpx2.Client(transport=transport), max_retries=0
        )
        return client.responses.with_raw_response.create(model="gpt-6.2-sol", input="Hello").headers
    else:
        other = anthropic.Anthropic(
            api_key="test-key-not-real", http_client=httpx2.Client(transport=transport), max_retries=0
        )
        raw = other.messages.with_raw_response.create(
            model="claude-haiku-5-5", max_tokens=5, messages=[{"role": "user", "content": "Hello"}]
        )
        return raw.headers


if __name__ == "__main__":
    now = datetime.fromisoformat("2027-01-15T07:30:00+00:00")
    for name, names in (
        ("anthropic_plenty", ANTHROPIC_HEADERS),
        ("anthropic_last_request", ANTHROPIC_HEADERS),
        ("openai_few_tokens", OPENAI_HEADERS),
    ):
        limits = read_limits(recorded_headers(name), names, now)
        print(
            f"{name}: {limits}\n    wait {wait_before(limits, 1500, now)} seconds before a call of about 1,500 tokens"
        )
