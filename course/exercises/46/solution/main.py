"""Step 4.4: a stream that breaks halfway, with both SDKs: what the screen shows, and what is saved.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play the models with the streams saved in recorded.json, through httpx2's
MockTransport; some of them lose the connection halfway on purpose. No network, no API key and no money. Run it with
`python main.py`.
"""

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import anthropic
import httpx2
import openai

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
MAX_TOKENS = 400
INSTRUCTIONS = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")
# What the front desk's screen shows under a draft that will not be finished.
NOTICE = "[This draft was cut off. Nothing has been saved; please answer the guest yourself.]"


@dataclass(frozen=True)
class Delta:
    """A piece of the draft's text, to show at once (step 4.2)."""

    text: str


@dataclass(frozen=True)
class End:
    """How a stream ended (step 4.2)."""

    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int


Piece = Delta | End


@dataclass(frozen=True)
class Draft:
    """A finished draft, saved for a member of staff to approve, edit or reject. Never sent by itself."""

    text: str


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


class Breaks(httpx2.SyncByteStream):
    """A recorded body that loses its connection after some of its events, as a real network can. Given."""

    def __init__(self, chunks: list[bytes], breaks_after: int | None) -> None:
        self.chunks, self.breaks_after = chunks, breaks_after

    def __iter__(self) -> Iterator[bytes]:
        yield from self.chunks[: self.breaks_after]
        if self.breaks_after is not None:
            raise httpx2.ReadError("the connection was lost")


def replaying(name: str, sent: list[httpx2.Request]) -> httpx2.Client:
    """An httpx2 client that answers each request with one recorded stream, broken where it says. Given."""
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    chunks = [f"event: {e['event']}\ndata: {json.dumps(e['data'])}\n\n".encode() for e in reply["events"]]

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, headers=reply["headers"], stream=Breaks(chunks, reply.get("breaks_after")))

    return httpx2.Client(transport=httpx2.MockTransport(replay))


def recorded_anthropic(name: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client played by one recorded stream, with the SDK's default retries left on. Given."""
    sent: list[httpx2.Request] = []
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=replaying(name, sent)), sent


def recorded_openai(name: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client played by one recorded stream, with the SDK's default retries left on. Given."""
    sent: list[httpx2.Request] = []
    return openai.OpenAI(api_key="test-key-not-real", http_client=replaying(name, sent)), sent


def error_type(error: anthropic.APIStatusError) -> str:
    """The `type` of the error in an Anthropic error event, such as "overloaded_error", or "unknown". Given."""
    body = error.body
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("type") or "unknown")
    return "unknown"


def from_anthropic(client: anthropic.Anthropic, text: str) -> Iterator[Piece]:
    """Step 4.2's pieces from a Messages API stream. Given: nothing to write."""
    events = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=MAX_TOKENS,
        system=INSTRUCTIONS,
        messages=[{"role": "user", "content": text}],
        stream=True,
    )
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


def from_openai(client: openai.OpenAI, text: str) -> Iterator[Piece]:
    """Step 4.2's pieces from a Responses API stream. Given: nothing to write."""
    events = client.responses.create(
        model=OPENAI_MODEL,
        instructions=INSTRUCTIONS,
        input=text,
        max_output_tokens=MAX_TOKENS,
        store=False,
        stream=True,
    )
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


def stream_draft(pieces: Iterable[Piece], screen: list[str], drafts: list[Draft]) -> Draft | ForAPerson:
    """Show a draft on the front desk's screen as it is written, and save it only when it is finished.

    - Each Delta's text goes on `screen` as it arrives.
    - An End that is finished, with text that is not only spaces: a Draft of the whole text, added to `drafts` and
      returned. Finished with no text, or only spaces: NOTICE goes on `screen` and the answer is "the reply holds no
      draft".
    - Any other End: NOTICE goes on `screen`, nothing is saved, and the answer is "the reply did not finish:
      <stopped_because>".
    - The connection is lost while the pieces are read, so either SDK raises its APIConnectionError: NOTICE goes on
      `screen`, nothing is saved, and the answer is "the stream broke after <n> characters", n being how much text
      arrived. The text already on the screen stays; it is never saved as a draft, and the request is not sent again.
    """
    text = ""
    try:
        for piece in pieces:
            if isinstance(piece, Delta):
                text += piece.text
                screen.append(piece.text)
            elif piece.finished and text.strip():
                draft = Draft(text)
                drafts.append(draft)
                return draft
            elif piece.finished:
                screen.append(NOTICE)
                return ForAPerson("the reply holds no draft")
            else:
                screen.append(NOTICE)
                return ForAPerson(f"the reply did not finish: {piece.stopped_because}")
    except (anthropic.APIConnectionError, openai.APIConnectionError):
        screen.append(NOTICE)
        return ForAPerson(f"the stream broke after {len(text)} characters")
    screen.append(NOTICE)
    return ForAPerson("the reply did not finish: no end")


if __name__ == "__main__":
    message = "Hello, what time does breakfast start on Sunday?"
    for provider, name in (("Anthropic", "breaks_midway"), ("OpenAI", "openai_breaks_midway")):
        client, sent = recorded_anthropic(name) if provider == "Anthropic" else recorded_openai(name)
        pieces = (
            from_anthropic(client, message) if isinstance(client, anthropic.Anthropic) else from_openai(client, message)
        )
        screen: list[str] = []
        drafts: list[Draft] = []
        print(f"{provider}: {stream_draft(pieces, screen, drafts)}")
        print(f"    screen: {screen}\n    saved: {drafts}, requests: {len(sent)}")
