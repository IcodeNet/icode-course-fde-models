"""Step 3.2: the same tool through OpenAI's Responses API, for the Acme Riverside Hotel's breakfast times.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx2
import openai
from openai.types.responses import (
    FunctionToolParam,
    Response,
    ResponseFunctionToolCall,
    ResponseInputItemParam,
)
from openai.types.responses.response_input_item_param import FunctionCallOutput
from pydantic import BaseModel, ConfigDict, ValidationError

MODEL = "gpt-6.2-sol"
MAX_OUTPUT_TOKENS = 300
INSTRUCTIONS = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given or that a tool returns, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")
TOOL_NAME = "breakfast_times"

Day = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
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

    # Step 3.1's class, given.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    day: Day


@dataclass
class Hotel:
    """The hotel's own system, as the tool sees it, with every query it ran. Given: nothing to write."""

    calls: list[BreakfastQuery] = field(default_factory=list)

    def breakfast_times(self, query: BreakfastQuery) -> str:
        self.calls.append(query)
        return f"Breakfast on {query.day.capitalize()} is served from {BREAKFAST[query.day]} in the river room."


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


def recorded_client(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client that sends nothing over the network. Given: nothing to write."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    client = openai.OpenAI(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(replay)),
        max_retries=0,
    )
    return client, sent


def breakfast_function() -> FunctionToolParam:
    """The tool definition the request sends, in the Responses API's shape.

    {"type": "function", "name": TOOL_NAME, "description": <step 3.1's description>, "parameters": BreakfastQuery's
    JSON schema, "strict": True}. BreakfastQuery has every field required and no extra fields, so a strict schema
    keeps it as it is (step 2.2).
    """
    return {
        "type": "function",
        "name": TOOL_NAME,
        "description": "The Acme Riverside Hotel's breakfast times for one day of the week.",
        "parameters": BreakfastQuery.model_json_schema(),
        "strict": True,
    }


def run_call(call: ResponseFunctionToolCall, hotel: Hotel) -> FunctionCallOutput | ForAPerson:
    """Run the function the model asked for, and give its output with the same `call_id`.

    - Any other name than TOOL_NAME is "the model asked for a tool it was not given", and nothing runs.
    - `arguments` is a JSON string the model wrote. It is parsed and validated as a BreakfastQuery in one step,
      before anything runs; text that is not JSON, or JSON that is not a BreakfastQuery, is "the tool input is not
      valid", and nothing runs.
    - Otherwise: {"type": "function_call_output", "call_id": <the call's call_id>, "output": <what the tool returns>}.
    """
    if call.name != TOOL_NAME:
        return ForAPerson("the model asked for a tool it was not given")
    try:
        query = BreakfastQuery.model_validate_json(call.arguments)
    except ValidationError:
        return ForAPerson("the tool input is not valid")
    return {"type": "function_call_output", "call_id": call.call_id, "output": hotel.breakfast_times(query)}


def ask(client: openai.OpenAI, turns: str | list[ResponseInputItemParam]) -> Response:
    """One request with the conversation so far and the tool, kept off the provider's side. Given: nothing to write."""
    return client.responses.create(
        model=MODEL,
        instructions=INSTRUCTIONS,
        input=turns,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        store=False,
        tools=[breakfast_function()],
    )


def sent_back(call: ResponseFunctionToolCall) -> ResponseInputItemParam:
    """A function_call item from the output, as an input item for the next request. Given: nothing to write."""
    return {"type": "function_call", "call_id": call.call_id, "name": call.name, "arguments": call.arguments}


def refused(response: Response) -> bool:
    """Whether a message in the output holds a refusal part, as in step 1.2. Given: nothing to write."""
    return any(part.type == "refusal" for item in response.output if item.type == "message" for part in item.content)


def answer(client: openai.OpenAI, text: str, hotel: Hotel) -> str | ForAPerson:
    """A draft reply to one guest message, with at most one round trip to the tool.

    1. Ask, with the guest's text as the input.
    2. A `status` other than "completed", in either response: "the reply did not complete: <status>".
    3. No function_call item in the output: the draft is `output_text`, and nothing ran.
    In either response, a refusal part (`refused`) is "the model refused", and a draft with no text, or only spaces, is
    "the reply holds no draft", as in step 1.2. The refusal is checked first, even when the response also asks for a
    function.
    4. Otherwise, run_call for every function_call item, in order; any ForAPerson is the answer. Then ask again with
       `store` still off, so the input carries the whole conversation: the guest's turn as {"role": "user",
       "content": text}, each call sent back with sent_back, then each output, in the same order.
    5. A second response that asks for a function again: "the model asked for another tool"; step 3.4 builds the
       loop. Otherwise its `output_text` is the draft.
    """
    first = ask(client, text)
    if first.status != "completed":
        return ForAPerson(f"the reply did not complete: {first.status}")
    if refused(first):
        return ForAPerson("the model refused")
    calls = [item for item in first.output if item.type == "function_call"]
    if not calls:
        return first.output_text if first.output_text.strip() else ForAPerson("the reply holds no draft")
    outputs: list[ResponseInputItemParam] = []
    for call in calls:
        output = run_call(call, hotel)
        if isinstance(output, ForAPerson):
            return output
        outputs.append(output)
    second = ask(client, [{"role": "user", "content": text}, *(sent_back(call) for call in calls), *outputs])
    if second.status != "completed":
        return ForAPerson(f"the reply did not complete: {second.status}")
    if refused(second):
        return ForAPerson("the model refused")
    if any(item.type == "function_call" for item in second.output):
        return ForAPerson("the model asked for another tool")
    return second.output_text if second.output_text.strip() else ForAPerson("the reply holds no draft")


if __name__ == "__main__":
    hotel = Hotel()
    client, sent = recorded_client("asks_for_sunday", "answers_sunday")
    print(answer(client, "Hello, what time does breakfast start on Sunday?", hotel))
    print(f"The tool ran {len(hotel.calls)} time(s), with {hotel.calls}.")
    print("The input of the second request:")
    print(json.dumps(json.loads(sent[1].content)["input"], indent=2))
