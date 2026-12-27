"""Step 4.3: a draft streamed through a FastAPI service to the front desk's screen, with the async SDK clients.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play the models with the streams saved in recorded.json, through httpx2's
MockTransport on an httpx2.AsyncClient, so they need no network, no API key and no money. Run it with
`python main.py`.
"""

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import asdict, dataclass
from pathlib import Path

import anthropic
import httpx2
import openai
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import Receive, Scope, Send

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
    """A piece of the draft's text, to show at once (step 4.2)."""

    text: str


@dataclass(frozen=True)
class End:
    """How a stream ended (step 4.2). Every stream of our own ends with exactly one."""

    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int


Piece = Delta | End
Pieces = AsyncGenerator[Piece, None]


@dataclass
class Wire:
    """What a recorded stream's connection saw: how many events were read from it, and whether it was closed."""

    events: int
    read: int = 0
    closed: bool = False


class RecordedBody(httpx2.AsyncByteStream):
    """A recorded stream's body, one event at a time, that keeps count on its Wire. Given: nothing to write."""

    def __init__(self, chunks: list[bytes], wire: Wire) -> None:
        self.chunks, self.wire = chunks, wire

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            await asyncio.sleep(0)
            self.wire.read += 1
            yield chunk

    async def aclose(self) -> None:
        self.wire.closed = True


def replaying(name: str) -> tuple[httpx2.AsyncClient, Wire]:
    """An httpx2 async client that answers with one recorded stream, and the Wire that watches it. Given."""
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    chunks = [f"event: {e['event']}\ndata: {json.dumps(e['data'])}\n\n".encode() for e in reply["events"]]
    wire = Wire(events=len(chunks))

    def replay(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, headers=reply["headers"], stream=RecordedBody(chunks, wire))

    return httpx2.AsyncClient(transport=httpx2.MockTransport(replay)), wire


def recorded_anthropic(name: str) -> tuple[anthropic.AsyncAnthropic, Wire]:
    """An AsyncAnthropic client played by one recorded stream. Given: nothing to write."""
    http_client, wire = replaying(name)
    return anthropic.AsyncAnthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), wire


def recorded_openai(name: str) -> tuple[openai.AsyncOpenAI, Wire]:
    """An AsyncOpenAI client played by one recorded stream. Given: nothing to write."""
    http_client, wire = replaying(name)
    return openai.AsyncOpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0), wire


def error_type(error: anthropic.APIStatusError) -> str:
    """The `type` of the error in an Anthropic error event, such as "overloaded_error", or "unknown". Given."""
    body = error.body
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("type") or "unknown")
    return "unknown"


async def anthropic_pieces(client: anthropic.AsyncAnthropic, text: str) -> Pieces:
    """Step 4.2's pieces from a Messages API stream, with the async client, and step 4.1's three input counts. Given.

    `async with stream` closes the provider's stream however this generator ends: at the End, on an error, or when
    whoever reads it stops early and closes it.
    """
    stream = await client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=MAX_TOKENS,
        system=INSTRUCTIONS,
        messages=[{"role": "user", "content": text}],
        stream=True,
    )
    async with stream:
        stop_reason: str | None = None
        inputs = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        output_tokens = 0
        try:
            async for event in stream:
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


async def openai_pieces(client: openai.AsyncOpenAI, text: str) -> Pieces:
    """Step 4.2's pieces from a Responses API stream, with the async client, every ending as in step 4.2. Given."""
    stream = await client.responses.create(
        model=OPENAI_MODEL,
        instructions=INSTRUCTIONS,
        input=text,
        max_output_tokens=MAX_TOKENS,
        store=False,
        stream=True,
    )
    async with stream:
        async for event in stream:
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
                    yield End(
                        False, f"incomplete: {details.reason if details and details.reason else 'unknown'}", *tokens
                    )
                else:
                    yield End(False, f"failed: {response.error.code if response.error else 'unknown'}", *tokens)
                return
            elif event.type == "error":
                yield End(False, f"error: {event.code or 'unknown'}", 0, 0)
                return
        yield End(False, "the stream ended without a final event", 0, 0)


def sse(event: str, data: dict[str, object]) -> str:
    """One server-sent event for the front desk's screen: an `event:` line, one `data:` line of JSON, a blank line.

    The JSON is `json.dumps(data)`, which writes a line break in the text as \\n, so the event stays on one data line.
    """
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def relay(pieces: Pieces, is_disconnected: Callable[[], Awaitable[bool]]) -> AsyncIterator[str]:
    """Pass a stream of pieces on to the screen as server-sent events, and stop the provider's stream when the
    screen goes away.

    - Before each piece is passed on, ask `is_disconnected()`. When it says True, stop at once: send nothing more.
    - A Delta becomes sse("delta", {"text": <text>}); the End becomes sse("end", <the End as a dict>), and nothing
      after it is read.
    - However it stops, the pieces are closed before relay returns (`contextlib.aclosing`), so the provider's stream
      is closed too, at once, not whenever Python next tidies up.
    """
    async with aclosing(pieces):
        async for piece in pieces:
            if await is_disconnected():
                return
            if isinstance(piece, End):
                yield sse("end", asdict(piece))
                return
            yield sse("delta", {"text": piece.text})


class DraftRequest(BaseModel):
    """A guest message to draft a reply for, sent by the front desk's screen."""

    model_config = ConfigDict(extra="forbid", strict=True)

    text: str = Field(min_length=1, max_length=2000)


Source = Callable[[str], Pieces]


class ClosingStreamingResponse(StreamingResponse):
    """Starlette's StreamingResponse, which also closes its body however the response ends. Given.

    In starlette 1.11.2, a `send` that fails part way (the screen's connection is gone) ends StreamingResponse's own
    loop over the body without closing it, so relay, and the provider's stream inside it, would be closed only when
    Python next tidies up. Closing the body here closes them at once.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            close = getattr(self.body_iterator, "aclose", None)
            if close is not None:
                await close()


def make_app(source: Source) -> FastAPI:
    """The front desk's service: POST /drafts/stream answers with the draft as server-sent events. Given.

    `source` turns the guest's text into pieces, from either provider; the route passes them through relay, with
    Starlette's `request.is_disconnected` to tell when the screen has gone away.
    """
    app = FastAPI(title="Acme Riverside Hotel front desk drafts")

    @app.post("/drafts/stream")
    async def stream_draft(draft: DraftRequest, request: Request) -> ClosingStreamingResponse:
        return ClosingStreamingResponse(
            relay(source(draft.text), request.is_disconnected), media_type="text/event-stream"
        )

    return app


async def demo() -> None:
    client, wire = recorded_anthropic("answered")

    async def never() -> bool:
        return False

    async for line in relay(anthropic_pieces(client, "When does breakfast start on Sunday?"), never):
        print(line, end="")
    print(f"Events read: {wire.read} of {wire.events}. Provider stream closed: {wire.closed}.")


if __name__ == "__main__":
    asyncio.run(demo())
