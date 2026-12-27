"""Step 4.2: streaming events from the Responses API, and one stream type of our own for both providers.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play the models with the streams saved in recorded.json, through httpx2's
MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import anthropic
import httpx2
import openai
from anthropic.types import RawMessageStreamEvent
from openai.types.responses import ResponseStreamEvent

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
MAX_TOKENS = 400
INSTRUCTIONS = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")


@dataclass(frozen=True)
class Delta:
    """A piece of the draft's text, to show at once."""

    text: str


@dataclass(frozen=True)
class End:
    """How a stream ended: whether the draft is finished, why it stopped, and the tokens it is charged for.

    Every stream of our own ends with exactly one End, whichever provider sent it and however it ended.
    """

    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int


Piece = Delta | End


def wire(name: str) -> bytes:
    """A recorded stream as the API writes it: an `event:` line, a `data:` line and a blank line each. Given."""
    events = json.loads(RECORDED.read_text(encoding="utf-8"))[name]["events"]
    return b"".join(f"event: {event['event']}\ndata: {json.dumps(event['data'])}\n\n".encode() for event in events)


def replaying(name: str) -> httpx2.Client:
    """An httpx2 client that answers every request with one recorded stream. Given: nothing to write."""
    headers = json.loads(RECORDED.read_text(encoding="utf-8"))[name]["headers"]
    return httpx2.Client(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, headers=headers, content=wire(name)))
    )


def anthropic_events(name: str) -> Iterator[RawMessageStreamEvent]:
    """The events of one recorded Messages API stream, read by the Anthropic SDK. Given: nothing to write."""
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=replaying(name), max_retries=0)
    return iter(
        client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=MAX_TOKENS,
            system=INSTRUCTIONS,
            messages=[{"role": "user", "content": "Hello"}],
            stream=True,
        )
    )


def openai_events(name: str) -> Iterator[ResponseStreamEvent]:
    """The events of one recorded Responses API stream, read by the OpenAI SDK. Given: nothing to write."""
    client = openai.OpenAI(api_key="test-key-not-real", http_client=replaying(name), max_retries=0)
    return iter(
        client.responses.create(
            model=OPENAI_MODEL,
            instructions=INSTRUCTIONS,
            input="Hello",
            max_output_tokens=MAX_TOKENS,
            store=False,
            stream=True,
        )
    )


def error_type(error: anthropic.APIStatusError) -> str:
    """The `type` of the error in an Anthropic error event, such as "overloaded_error", or "unknown". Given."""
    body = error.body
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("type") or "unknown")
    return "unknown"


def pieces_from_messages(events: Iterable[RawMessageStreamEvent]) -> Iterator[Piece]:
    """Step 4.1's reading of a Messages API stream, as our own pieces, for text only. Given: nothing to write."""
    stop_reason: str | None = None
    inputs = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    output_tokens = 0
    try:
        for event in events:
            if event.type == "message_start":
                inputs = {name: getattr(event.message.usage, name) or 0 for name in inputs}
                output_tokens = event.message.usage.output_tokens
            elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                yield Delta(event.delta.text)
            elif event.type == "message_delta":
                stop_reason, output_tokens = event.delta.stop_reason, event.usage.output_tokens
                for name in inputs:
                    if getattr(event.usage, name) is not None:
                        inputs[name] = getattr(event.usage, name)
            elif event.type == "message_stop":
                yield End(stop_reason == "end_turn", stop_reason or "unknown", sum(inputs.values()), output_tokens)
                return
    except anthropic.APIStatusError as error:
        # An error event in the stream: the SDK raises while it reads (step 4.1). One End, the counts so far.
        yield End(False, f"error: {error_type(error)}", sum(inputs.values()), output_tokens)
        return
    yield End(False, "the stream ended without message_stop", sum(inputs.values()), output_tokens)


def pieces_from_responses(events: Iterable[ResponseStreamEvent]) -> Iterator[Piece]:
    """A Responses API stream as our own pieces: each text delta at once, then exactly one End.

    - "response.output_text.delta": Delta(the event's `delta`).
    - "response.completed": End(True, "completed", ...), with the tokens from the event's `response.usage`.
    - "response.incomplete": End(False, "incomplete: <reason>", ...), the reason from `incomplete_details`, or
      "unknown".
    - "response.failed": End(False, "failed: <code>", ...), the code from the response's `error`, or "unknown".
    - "error": End(False, "error: <code>", 0, 0), the event's own `code`, or "unknown". The SDK passes this event on
      like any other; it does not raise.
    Each End ends the pieces; any other event is ignored. The tokens are 0 when the response has no `usage`. A
    stream that runs out with no End of these kinds ends with End(False, "the stream ended without a final event",
    0, 0).
    """
    for event in events:
        if event.type == "response.output_text.delta":
            yield Delta(event.delta)
        elif event.type in ("response.completed", "response.incomplete", "response.failed"):
            response = event.response
            usage = response.usage
            tokens = (usage.input_tokens, usage.output_tokens) if usage else (0, 0)
            if event.type == "response.completed":
                yield End(True, "completed", *tokens)
            elif event.type == "response.incomplete":
                details = response.incomplete_details
                yield End(False, f"incomplete: {details.reason if details and details.reason else 'unknown'}", *tokens)
            else:
                yield End(False, f"failed: {response.error.code if response.error else 'unknown'}", *tokens)
            return
        elif event.type == "error":
            yield End(False, f"error: {event.code or 'unknown'}", 0, 0)
            return
    yield End(False, "the stream ended without a final event", 0, 0)


def show(pieces: Iterable[Piece], screen: list[str]) -> End:
    """Put each Delta's text on `screen` as it arrives, and give back the End, whichever provider sent the pieces.

    Pieces after the first End are never read. Pieces that end with no End at all give End(False, "the stream ended
    without a final event", 0, 0).
    """
    for piece in pieces:
        if isinstance(piece, End):
            return piece
        screen.append(piece.text)
    return End(False, "the stream ended without a final event", 0, 0)


if __name__ == "__main__":
    for provider, pieces in [
        ("Anthropic", pieces_from_messages(anthropic_events("anthropic_answered"))),
        ("OpenAI", pieces_from_responses(openai_events("answered"))),
        ("OpenAI, failed", pieces_from_responses(openai_events("failed_midway"))),
    ]:
        screen: list[str] = []
        end = show(pieces, screen)
        print(f"{provider}: the screen showed {screen}\n    -> {end}")
