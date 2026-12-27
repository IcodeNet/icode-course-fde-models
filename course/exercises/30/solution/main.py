"""Step 3.1: one tool, one round trip, with the Anthropic SDK, for the Acme Riverside Hotel's breakfast times.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import anthropic
import httpx2
from anthropic.types import Message, MessageParam, ToolParam, ToolResultBlockParam, ToolUseBlock
from pydantic import BaseModel, ConfigDict, ValidationError

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 300
SYSTEM = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given or that a tool returns, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")
TOOL_NAME = "breakfast_times"

Day = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# The hotel's breakfast times, from its own system. Every one is invented.
BREAKFAST = {
    "monday": "7:00 to 10:00",
    "tuesday": "7:00 to 10:00",
    "wednesday": "7:00 to 10:00",
    "thursday": "7:00 to 10:00",
    "friday": "7:00 to 10:00",
    "saturday": "7:30 to 11:00",
    "sunday": "7:30 to 11:00",
}


class BreakfastQuery(BaseModel):
    """The day of the week to give breakfast times for."""

    # Module 2's rules: every field required, no defaults, no extra fields, nothing converted on the way in.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    day: Day


@dataclass
class Hotel:
    """The hotel's own system, as the tool sees it. Given: nothing to write.

    `calls` keeps every query the tool was run with, so a test can see whether it ran, and with what.
    """

    calls: list[BreakfastQuery] = field(default_factory=list)

    def breakfast_times(self, query: BreakfastQuery) -> str:
        self.calls.append(query)
        return f"Breakfast on {query.day.capitalize()} is served from {BREAKFAST[query.day]} in the river room."


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


def recorded_client(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that sends nothing over the network. Given: nothing to write.

    Each request it makes gets the next of the named replies from recorded.json. It returns the client and the list of
    requests it has made, so a test can read every request, the tool results included.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(replay)),
        max_retries=0,
    )
    return client, sent


def breakfast_tool() -> ToolParam:
    """The tool definition the request sends.

    - `name` is TOOL_NAME.
    - `description` says what the tool does, for the model: "The Acme Riverside Hotel's breakfast times for one day
      of the week."
    - `input_schema` is BreakfastQuery's JSON schema.
    - `strict` is True.
    """
    return {
        "name": TOOL_NAME,
        "description": "The Acme Riverside Hotel's breakfast times for one day of the week.",
        "input_schema": BreakfastQuery.model_json_schema(),
        "strict": True,
    }


def run_tool(block: ToolUseBlock, hotel: Hotel) -> ToolResultBlockParam | ForAPerson:
    """Run the tool the model asked for, and give its result in a `tool_result` block with the same id.

    - A tool with any other name than TOOL_NAME is "the model asked for a tool it was not given", and nothing runs.
    - The input is validated as a BreakfastQuery before anything runs. Input that does not validate is "the tool
      input is not valid", and nothing runs.
    - Otherwise: {"type": "tool_result", "tool_use_id": <the block's id>, "content": <what the tool returns>}.
    """
    if block.name != TOOL_NAME:
        return ForAPerson("the model asked for a tool it was not given")
    try:
        query = BreakfastQuery.model_validate(block.input)
    except ValidationError:
        return ForAPerson("the tool input is not valid")
    return {"type": "tool_result", "tool_use_id": block.id, "content": hotel.breakfast_times(query)}


def ask(client: anthropic.Anthropic, messages: list[MessageParam]) -> Message:
    """One request with the conversation so far and the tool. Given: nothing to write."""
    return client.messages.create(
        model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM, messages=messages, tools=[breakfast_tool()]
    )


def text_of(message: Message) -> str:
    """The text of every text block, joined in order. Given: nothing to write."""
    return "".join(block.text for block in message.content if block.type == "text")


def answer(client: anthropic.Anthropic, text: str, hotel: Hotel) -> str | ForAPerson:
    """A draft reply to one guest message, with at most one round trip to the tool.

    1. Ask, with the guest's text as the one user turn.
    2. "end_turn": the draft is the reply's text, and the tool never ran. A reply with no text, or only spaces, in
       either request, is "the reply holds no draft".
    3. "tool_use": run_tool for every tool_use block, in order; any ForAPerson is the answer. Then ask again with
       three turns: the guest's, the reply sent back as it came (`to_param()`), and one user turn holding the
       tool_result blocks. "end_turn" then gives the draft.
    4. Any other stop, in either reply: "the reply stopped early: <stop_reason>". A second request for a tool is one
       too; step 3.4 builds the loop.
    """
    turns: list[MessageParam] = [{"role": "user", "content": text}]
    first = ask(client, turns)
    if first.stop_reason == "end_turn":
        draft = text_of(first)
        return draft if draft.strip() else ForAPerson("the reply holds no draft")
    if first.stop_reason != "tool_use":
        return ForAPerson(f"the reply stopped early: {first.stop_reason}")
    results: list[ToolResultBlockParam] = []
    for block in first.content:
        if block.type == "tool_use":
            result = run_tool(block, hotel)
            if isinstance(result, ForAPerson):
                return result
            results.append(result)
    second = ask(client, [*turns, first.to_param(), {"role": "user", "content": results}])
    if second.stop_reason != "end_turn":
        return ForAPerson(f"the reply stopped early: {second.stop_reason}")
    draft = text_of(second)
    return draft if draft.strip() else ForAPerson("the reply holds no draft")


if __name__ == "__main__":
    hotel = Hotel()
    client, sent = recorded_client("asks_for_sunday", "answers_sunday")
    print(answer(client, "Hello, what time does breakfast start on Sunday?", hotel))
    print(f"The tool ran {len(hotel.calls)} time(s), with {hotel.calls}.")
    print("What the second request sent back:")
    print(json.dumps(json.loads(sent[1].content)["messages"][1:], indent=2))
