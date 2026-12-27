"""Step 6.1: counting a request's tokens before it is sent, and refusing one that is too big.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play both providers with the replies saved in recorded.json, through
httpx2's MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import anthropic
import httpx2
import openai

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
# The longest reply the front desk asks for, in tokens: the request's max_tokens (step 1.1).
MAX_TOKENS = 300
# The hotel's own cap on what one request may send, in tokens, whatever the model's window: a guest message with
# the hotel's instructions fits in far less, so a request over it is a mistake (a pasted document, a loop that keeps
# adding history), and it is refused before it costs anything. A setting, not a fact about any model.
INPUT_CAP = 8_000
RECORDED = Path(__file__).with_name("recorded.json")


@dataclass(frozen=True)
class Size:
    """What a request would send, the most it may send, and whether it may be sent. `reason` is None when it fits."""

    input_tokens: int
    limit: int
    reason: str | None


def recorded(*names: str) -> tuple[httpx2.Client, list[httpx2.Request]]:
    """An httpx2 client answered by the named replies in turn, and the requests it received. Given."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[names[min(len(sent), len(names)) - 1]]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    return httpx2.Client(transport=httpx2.MockTransport(answer)), sent


def recorded_anthropic(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client played by the named replies, with no retries of the SDK's own. Given."""
    http_client, sent = recorded(*names)
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def recorded_openai(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client played by the named replies, with no retries of the SDK's own. Given."""
    http_client, sent = recorded(*names)
    return openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def count_anthropic(client: anthropic.Anthropic, system: str, text: str) -> int:
    """The input tokens of the request step 1.1 would send, counted by Anthropic's `messages.count_tokens`.

    Send the same `model` (ANTHROPIC_MODEL), `system` and `messages` (one user message with `text`) as the real
    request, and return the reply's `input_tokens`. Nothing is generated, so no `max_tokens`.
    """
    counted = client.messages.count_tokens(
        model=ANTHROPIC_MODEL, system=system, messages=[{"role": "user", "content": text}]
    )
    return counted.input_tokens


def count_openai(client: openai.OpenAI, instructions: str, text: str) -> int:
    """The input tokens of the request step 1.2 would send, counted by OpenAI's `responses.input_tokens.count`.

    Send the same `model` (OPENAI_MODEL), `instructions` and `input` (`text`) as the real request, and return the
    reply's `input_tokens`.
    """
    counted = client.responses.input_tokens.count(model=OPENAI_MODEL, instructions=instructions, input=text)
    return counted.input_tokens


def size_check(input_tokens: int, window: int | None, cap: int = INPUT_CAP) -> Size:
    """Whether a request of `input_tokens` may be sent: the limit is the smaller of the hotel's `cap` and the model's
    input `window` (None when the provider did not say, and then the cap alone).

    - At or under the limit: Size(input_tokens, limit, None).
    - Over the model's window: reason "too big for the model's window (<input_tokens> of <window> tokens)".
    - Otherwise over the cap: reason "over the hotel's cap (<input_tokens> of <cap> tokens)".
    """
    limit = cap if window is None else min(cap, window)
    if input_tokens <= limit:
        return Size(input_tokens, limit, None)
    if window is not None and input_tokens > window:
        return Size(input_tokens, limit, f"too big for the model's window ({input_tokens} of {window} tokens)")
    return Size(input_tokens, limit, f"over the hotel's cap ({input_tokens} of {cap} tokens)")


def checked_draft(client: anthropic.Anthropic, system: str, text: str, cap: int = INPUT_CAP) -> Size | str:
    """A draft from the Anthropic model, only after the request is counted and fits; otherwise the Size that refused.

    Count with count_anthropic, read the model's input window from `client.models.retrieve(ANTHROPIC_MODEL)`
    (`max_input_tokens`), and judge with size_check. Only when it fits, send `messages.create` with the same model,
    system and message, and MAX_TOKENS, and return the reply's text.
    """
    size = size_check(
        count_anthropic(client, system, text), client.models.retrieve(ANTHROPIC_MODEL).max_input_tokens, cap
    )
    if size.reason is not None:
        return size
    message = client.messages.create(
        model=ANTHROPIC_MODEL, max_tokens=MAX_TOKENS, system=system, messages=[{"role": "user", "content": text}]
    )
    return "".join(block.text for block in message.content if block.type == "text")


if __name__ == "__main__":
    system = "You draft replies for the front desk of the Acme Riverside Hotel."
    client, _ = recorded_anthropic("counted_small", "model_info", "answered")
    print(checked_draft(client, system, "Hello, what time is breakfast on Sunday?"))
    client, sent = recorded_anthropic("counted_huge", "model_info")
    print(checked_draft(client, system, "Hello, here is my whole booking history: ..."), f"requests: {len(sent)}")
