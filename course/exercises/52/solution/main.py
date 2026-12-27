"""Step 5.2: which errors are worth another try, and one layer of retries of our own, with tenacity.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play the models with the replies saved in recorded.json, through httpx2's
MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
from collections.abc import Callable
from pathlib import Path

import anthropic
import httpx2
import openai
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300
RECORDED = Path(__file__).with_name("recorded.json")
# Our one layer of retries: three attempts in all, waiting half a second, then one second, each with up to half a
# second of jitter (a random extra wait, so that many clients do not all try again at the same moment).
ATTEMPTS = 3
# Status codes worth another try: a request timeout, a conflict and a rate limit. Every status of 500 or more (a
# server error, a bad gateway, a service unavailable, a gateway timeout, an overload) is worth one too, as both SDKs
# decide for their own retries.
RETRYABLE = frozenset({408, 409, 429})


def recorded_anthropic(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client with the SDK's default retries, answered by the named replies in turn; "refused" is a
    connection that cannot be made. Given: nothing to write."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        name = names[min(len(sent), len(names)) - 1]
        if name == "refused":
            raise httpx2.ConnectError("connection refused", request=request)
        reply = recorded[name]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    transport = httpx2.MockTransport(replay)
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=httpx2.Client(transport=transport)), sent


def recorded_openai(name: str) -> openai.OpenAI:
    """An OpenAI client answered by one recorded reply, with no retries of its own. Given: nothing to write."""
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    transport = httpx2.MockTransport(lambda request: httpx2.Response(reply["status"], json=reply["body"]))
    return openai.OpenAI(api_key="test-key-not-real", http_client=httpx2.Client(transport=transport), max_retries=0)


def worth_retrying(error: BaseException) -> bool:
    """Whether one more attempt could succeed, for either SDK's errors.

    - A connection that could not be made, or a reply that did not come in time (both SDKs' APIConnectionError,
      of which APITimeoutError is one kind): yes.
    - An error status (both SDKs' APIStatusError): yes only when its `status_code` is in RETRYABLE or is 500 or
      more.
    - Anything else, such as a ValidationError of our own: no.
    """
    if isinstance(error, (anthropic.APIConnectionError, openai.APIConnectionError)):
        return True
    if isinstance(error, (anthropic.APIStatusError, openai.APIStatusError)):
        return error.status_code in RETRYABLE or error.status_code >= 500
    return False


def one_layer(client: anthropic.Anthropic) -> anthropic.Anthropic:
    """A copy of the client with the SDK's own retries turned off (`max_retries=0`), so ours are the only layer."""
    return client.with_options(max_retries=0)


def with_retries[T](call: Callable[[], T], sleep: Callable[[float], None]) -> T:
    """Run `call`, and try again while it raises an error that is worth_retrying, up to ATTEMPTS attempts in all.

    Use tenacity's Retrying with `retry_if_exception(worth_retrying)`, `stop_after_attempt(ATTEMPTS)`,
    `wait_exponential_jitter(multiplier=0.5, max=4, jitter=0.5)`, the `sleep` given (the tests pass one that only
    records), and `reraise=True`, so that the last error itself is raised, not tenacity's RetryError. An error not
    worth retrying is raised at once.
    """
    retrying = Retrying(
        retry=retry_if_exception(worth_retrying),
        stop=stop_after_attempt(ATTEMPTS),
        wait=wait_exponential_jitter(multiplier=0.5, max=4, jitter=0.5),
        sleep=sleep,
        reraise=True,
    )
    return retrying(call)


def draft(client: anthropic.Anthropic, text: str, sleep: Callable[[float], None]) -> anthropic.types.Message:
    """One draft, with one layer of retries: ours, around a client whose own are off. Given: nothing to write."""
    quiet = one_layer(client)
    return with_retries(
        lambda: quiet.messages.create(model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}]),
        sleep,
    )


if __name__ == "__main__":
    for names in (("overloaded", "answered"), ("server_error", "server_error", "server_error"), ("unauthorized",)):
        client, sent = recorded_anthropic(*names)
        waits: list[float] = []
        result: object
        try:
            result = draft(client, "Hello", waits.append).content[0]
        except anthropic.APIStatusError as error:
            result = f"{type(error).__name__} ({error.status_code})"
        print(f"{' then '.join(names)}: {result}; requests {len(sent)}, waits {[round(w, 2) for w in waits]}")
