"""Step 5.1: what the SDKs already do when a call fails or is slow, and the settings for a guest-facing call.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
import math
from pathlib import Path

import anthropic
import httpx2

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300
RECORDED = Path(__file__).with_name("recorded.json")
# A guest-facing call: the front desk waits for the draft, so it waits at most this long for a reply to start
# arriving, with one retry after a failure the SDK retries. Five seconds to connect is the SDKs' own default.
GUEST_READ_SECONDS = 20.0
CONNECT_SECONDS = 5.0
GUEST_RETRIES = 1


def recorded_client(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client with the SDK's own defaults, answered by the named replies in turn. Given.

    Unlike the clients of earlier steps, it keeps the SDK's default retries and timeout, because this step is about
    them. The last reply answers any request after it.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(replay))
    )
    return client, sent


def ask(client: anthropic.Anthropic, text: str) -> anthropic.types.Message:
    """One call to the Messages API. Given: nothing to write."""
    return client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}])


def guest_facing(client: anthropic.Anthropic) -> anthropic.Anthropic:
    """A copy of the client for calls a guest waits on, made with `with_options`; the client itself is unchanged.

    Its timeout waits CONNECT_SECONDS to connect and GUEST_READ_SECONDS for everything else
    (`httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS)`), and it retries at most GUEST_RETRIES times.
    """
    return client.with_options(
        timeout=httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS), max_retries=GUEST_RETRIES
    )


def asked_wait(headers: httpx2.Headers) -> float | None:
    """How many seconds a reply asks the client to wait before trying again, as the Anthropic SDK reads it.

    - `retry-after-ms`, a number of milliseconds, comes first: that number divided by 1000.
    - Otherwise `retry-after`, a number of seconds (a decimal is allowed): that number.
    - Neither, or a value that is not a number: None. (The SDK also reads `retry-after` written as a date; this
      function does not.)
    - The first header that is a number decides, as in the SDK, but only a wait of more than 0 that is finite counts:
      "0", "-5", "nan" or "inf" give None. (The SDK then uses its own backoff, except for "inf", which it obeys up to
      its platform limit of about 50 days.)
    """
    for name, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):
        value = headers.get(name)
        if value is not None:
            try:
                wait = float(value) / divisor
            except ValueError:
                continue
            return wait if math.isfinite(wait) and wait > 0 else None
    return None


if __name__ == "__main__":
    client, sent = recorded_client("server_error", "answered")
    print(f"Default client, one 500 then an answer: {ask(client, 'Hello').content[0]}, requests: {len(sent)}")
    print(f"Default timeout: {client.timeout}, retries: {client.max_retries}")
    guest = guest_facing(client)
    print(f"Guest-facing copy: {guest.timeout}, retries: {guest.max_retries}")
    print(f"A 429 asking to wait: {asked_wait(httpx2.Headers({'retry-after-ms': '1500'}))} seconds")
