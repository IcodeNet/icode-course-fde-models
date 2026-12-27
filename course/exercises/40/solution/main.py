"""Step 4.1: server-sent events from the Messages API, read as they arrive, for the Acme Riverside Hotel's front desk.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the streams saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import anthropic
import httpx2
from anthropic.types import RawMessageStreamEvent

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 400
SYSTEM = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")


@dataclass(frozen=True)
class ToolCall:
    """A tool the model asked for, with its input read from the JSON pieces once its block stopped."""

    id: str
    name: str
    input: dict[str, object]


@dataclass(frozen=True)
class Streamed:
    """What one stream came to, the same facts as step 1.1's Reply, and the tools the model asked for.

    `finished` is true only when the stream reached `message_stop` and its `stop_reason` is "end_turn".
    """

    text: str
    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int
    tool_calls: tuple[ToolCall, ...]


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


def recorded_client(name: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that answers with one recorded stream, as server-sent events. Given: nothing to write.

    Each event in recorded.json is written to the wire as the API writes it: an `event:` line, a `data:` line of JSON
    and a blank line.
    """
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    body = b"".join(
        f"event: {event['event']}\ndata: {json.dumps(event['data'])}\n\n".encode() for event in reply["events"]
    )
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(reply["status"], headers=reply["headers"], content=body)

    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(replay)),
        max_retries=0,
    )
    return client, sent


def read_stream(events: Iterable[RawMessageStreamEvent], screen: list[str]) -> Streamed:
    """Read a stream of events as they arrive: text to the screen at once, everything else kept for the end.

    - "message_start": the three input counts (`input_tokens`, `cache_creation_input_tokens` and
      `cache_read_input_tokens`, a missing one as 0) and the output tokens so far, from `message.usage`.
    - "content_block_start": a "tool_use" block starts collecting the JSON of its input, by the block's `index`.
    - "content_block_delta": a "text_delta" is added to the text and appended to `screen` as it is; an
      "input_json_delta" is added to its tool's JSON, and never shown.
    - "content_block_stop": a tool's JSON, now whole, is read with json.loads into a ToolCall.
    - "message_delta": the `stop_reason`, and the output tokens, which are a running total that replaces the earlier
      count. Each of the three input counts it gives (not None) replaces that same count; one it leaves out keeps
      the value from message_start.
    - "message_stop": the stream is complete.
    - Any other event is ignored.
    `input_tokens` is the three input counts added up at the end, as in step 1.1. `stopped_because` is the
    `stop_reason`, or "unknown" when none came.
    """
    text = ""
    stop_reason: str | None = None
    inputs = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    output_tokens = 0
    complete = False
    tools: dict[int, tuple[str, str, str]] = {}
    calls: list[ToolCall] = []
    for event in events:
        if event.type == "message_start":
            usage = event.message.usage
            inputs = {name: getattr(usage, name) or 0 for name in inputs}
            output_tokens = usage.output_tokens
        elif event.type == "content_block_start":
            if event.content_block.type == "tool_use":
                tools[event.index] = (event.content_block.id, event.content_block.name, "")
        elif event.type == "content_block_delta":
            if event.delta.type == "text_delta":
                text += event.delta.text
                screen.append(event.delta.text)
            elif event.delta.type == "input_json_delta" and event.index in tools:
                tool_id, name, partial = tools[event.index]
                tools[event.index] = (tool_id, name, partial + event.delta.partial_json)
        elif event.type == "content_block_stop":
            if event.index in tools:
                tool_id, name, partial = tools.pop(event.index)
                calls.append(ToolCall(id=tool_id, name=name, input=json.loads(partial or "{}")))
        elif event.type == "message_delta":
            stop_reason = event.delta.stop_reason
            output_tokens = event.usage.output_tokens
            for name in inputs:
                if getattr(event.usage, name) is not None:
                    inputs[name] = getattr(event.usage, name)
        elif event.type == "message_stop":
            complete = True
    return Streamed(
        text=text,
        finished=complete and stop_reason == "end_turn",
        stopped_because=stop_reason or "unknown",
        input_tokens=sum(inputs.values()),
        output_tokens=output_tokens,
        tool_calls=tuple(calls),
    )


def stream_reply(client: anthropic.Anthropic, text: str, screen: list[str]) -> Streamed | ForAPerson:
    """Stream a draft reply to one guest message onto `screen`.

    The request is step 1.1's, with `stream=True`. An `error` event in the stream makes the SDK raise
    `anthropic.APIStatusError` while the events are read: that is "the stream ended with an error event", and what
    the screen already shows stays as it is. Otherwise, whatever read_stream says.
    """
    events = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": text}],
        stream=True,
    )
    try:
        return read_stream(events, screen)
    except anthropic.APIStatusError:
        return ForAPerson("the stream ended with an error event")


if __name__ == "__main__":
    for name in ("answered", "asks_for_tool", "overloaded_midway"):
        client, _ = recorded_client(name)
        screen: list[str] = []
        result = stream_reply(client, "Hello, what time does breakfast start on Sunday?", screen)
        print(f"{name}: the screen showed {screen}\n    -> {result}")
