"""Step 2.2: the same schema through OpenAI's Responses API, for the Acme Riverside Hotel's guest messages.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx2
import openai
from openai.types.responses import ParsedResponse
from pydantic import BaseModel, ConfigDict, ValidationError

# The model named in each request, from the OpenAI SDK's own README. The recorded replies answer whatever it names.
MODEL = "gpt-6.2-sol"
# The most tokens the reply may have, reasoning tokens included.
MAX_OUTPUT_TOKENS = 200
INSTRUCTIONS = "You sort guest messages for the front desk of the Acme Riverside Hotel."
RECORDED = Path(__file__).with_name("recorded.json")

TONIGHT = [
    ("Can I park my car at the hotel on Friday night?", "sorted"),
    ("The heating in room 214 has been off since 6pm and my daughter is cold. Please send someone.", "urgent_room"),
    ("Is the spa open late?", "refused"),
    ("I'd like to add a night to my booking, please.", "cut_off"),
]


class Triage(BaseModel):
    """A guest message sorted for the front desk of the Acme Riverside Hotel."""

    # Step 2.1's class, given. Every field is required, none has a default, and no extra field is allowed, so the
    # OpenAI SDK has nothing to change when it makes the schema strict.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Literal["booking", "parking", "breakfast", "complaint", "other"]
    urgent: bool
    room_number: str | None


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


def recorded_client(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client that sends nothing over the network. Given: nothing to write.

    Each request it makes gets the next of the named replies from recorded.json. It returns the client and the list of
    requests it has made, so a test can read the schema that would have left the hotel.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    client = openai.OpenAI(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )
    return client, sent


def sent_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The strict schema the OpenAI SDK sends for a class, read from a request that never leaves this computer. Given.

    It asks for a reply through a fake transport and returns `text.format` from the request body. The reply it gets
    back is empty, so the SDK's own reading of it is not used.
    """
    sent: list[httpx2.Request] = []
    body = json.loads(RECORDED.read_text(encoding="utf-8"))["refused"]["body"]

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json=body)

    client = openai.OpenAI(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )
    client.responses.parse(model=MODEL, input="Hello", text_format=model, store=False)
    return dict(json.loads(sent[0].content)["text"]["format"])


def ask_for_triage(client: openai.OpenAI, text: str) -> ParsedResponse[Triage]:
    """One call to `responses.parse` for one guest message, with Triage as the `text_format`.

    It sends MODEL, INSTRUCTIONS, the guest's text as `input`, MAX_OUTPUT_TOKENS and `store` set to False: a triage has
    no reason to be kept on the provider's side. The SDK sends Triage's schema in `text.format`, with `strict: true`.
    """
    return client.responses.parse(
        model=MODEL,
        instructions=INSTRUCTIONS,
        input=text,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        store=False,
        text_format=Triage,
    )


def read_triage(response: ParsedResponse[Triage]) -> Triage | ForAPerson:
    """The Triage in a parsed response, or why a person must read the message. In this order:

    - `status` "incomplete": "the reply is incomplete: <reason>", the reason from `incomplete_details`, or "unknown".
    - Any other `status` but "completed": "the reply did not complete: <status>", or "unknown" when there is none.
    - A message in the output holds a refusal part: "the model refused".
    - No `output_parsed` (no final answer in the output): "the reply holds no triage".
    - Otherwise, the `output_parsed`.
    """
    if response.status == "incomplete":
        details = response.incomplete_details
        return ForAPerson(f"the reply is incomplete: {details.reason if details and details.reason else 'unknown'}")
    if response.status != "completed":
        return ForAPerson(f"the reply did not complete: {response.status or 'unknown'}")
    if any(part.type == "refusal" for item in response.output if item.type == "message" for part in item.content):
        return ForAPerson("the model refused")
    parsed = response.output_parsed
    if parsed is None:
        return ForAPerson("the reply holds no triage")
    return parsed


def triage(client: openai.OpenAI, text: str) -> Triage | ForAPerson:
    """Sort one guest message.

    `responses.parse` validates the text of the reply against Triage before it returns, so text that does not fit
    raises Pydantic's ValidationError: that is "the reply is not a triage". Otherwise, whatever read_triage says.
    """
    try:
        response = ask_for_triage(client, text)
    except ValidationError:
        return ForAPerson("the reply is not a triage")
    return read_triage(response)


def strict_problems(model: type[BaseModel]) -> list[str]:
    """What a class says that a strict schema cannot keep, one line per problem, so a test can refuse the class.

    - When `model_config` does not set `extra` to "forbid": "extra fields: the class does not refuse them".
    - Then, for each field that is not required (it has a default, or a default factory), in the order of the class:
      "<field>: has a default, and a strict schema makes every field required".
    An empty list means the SDK has nothing to change: the schema it sends says what the class says.
    """
    problems = []
    if model.model_config.get("extra") != "forbid":
        problems.append("extra fields: the class does not refuse them")
    for name, field in model.model_fields.items():
        if not field.is_required():
            problems.append(f"{name}: has a default, and a strict schema makes every field required")
    return problems


if __name__ == "__main__":
    client, sent = recorded_client(*(name for _, name in TONIGHT))
    for text, _ in TONIGHT:
        print(f"{text}\n    -> {triage(client, text)}")
    print("The schema that left the hotel with each request:")
    print(json.dumps(json.loads(sent[0].content)["text"], indent=2))
    print(f"Problems the class has for a strict schema: {strict_problems(Triage) or 'none'}")
