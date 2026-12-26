"""Step 0.2: one call to a model sorts the Acme Riverside Hotel's guest messages, and meets real replies.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import anthropic
import httpx2
from anthropic.types import Message
from pydantic import BaseModel, ConfigDict, ValidationError

# The model named in each request. The recorded replies answer whatever the request names; Module 1 shows how to
# choose one, and how to try a real one for free with Ollama.
MODEL = "claude-haiku-5-5"
# The most tokens (pieces of words) the reply may have. The model stops there, even in the middle of a word.
MAX_TOKENS = 60
SYSTEM = (
    "You sort guest messages for the Acme Riverside Hotel. Answer with JSON only, in this shape: "
    '{"intent": "booking" | "parking" | "breakfast" | "complaint" | "other", "urgent": true | false}'
)
RECORDED = Path(__file__).with_name("recorded.json")

# Tonight's guest messages, each with the name of the reply that recorded.json holds for it.
TONIGHT = [
    ("Can I park my car at the hotel on Friday night?", "sorted"),
    ("What time does breakfast start on Sunday?", "chatty"),
    ("The heating in room 214 has been off since 6pm and my daughter is cold. Please send someone.", "cut_off"),
    ("Is the spa open late?", "made_up"),
    ("I'd like to add a night to my booking, please.", "overloaded"),
]


def recorded_client(*names: str, max_retries: int = 0) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that sends nothing over the network. Given: nothing to write.

    Each request it makes gets the next of the named replies from recorded.json. It returns the client and the list of
    requests it has made, so a test can count them. `max_retries=0` turns off the SDK's own retries, so each recorded
    reply is used once; the SDK's default is 2.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=max_retries,
    )
    return client, sent


def ask(client: anthropic.Anthropic, text: str) -> Message:
    """One call to the Messages API with one guest message. Given: nothing to write."""
    return client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": text}],
    )


def first_script(client: anthropic.Anthropic, text: str) -> dict[str, Any]:
    """The first script: right for the reply it was written for."""
    reply = ask(client, text)
    return dict(json.loads(reply.content[0].text))  # type: ignore[union-attr]


class Triage(BaseModel):
    """A sorted guest message: the shape the system prompt asks for, and nothing else."""

    model_config = ConfigDict(extra="forbid", strict=True)

    intent: Literal["booking", "parking", "breakfast", "complaint", "other"]
    urgent: bool


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why."""

    reason: str


def field_name(location: tuple[int | str, ...]) -> str:
    """How a reason names the place of one validation problem. Given: nothing to write."""
    if not location:
        return "reply"
    return str(location[0]) if location[0] in Triage.model_fields else "an unknown field"


def read_reply(message: Message) -> Triage | ForAPerson:
    """Read the model's reply as a Triage, or say why a person must read the guest's message.

    - The reply stopped for any reason other than "end_turn": "the reply stopped early: <stop_reason>".
    - Its text blocks, joined, are not JSON: "the reply is not JSON".
    - The JSON is not a Triage: "the reply is not a triage: <fields>", naming each Triage field that is wrong or
      missing, once, in the order Pydantic reports them, joined with ", ". A field that Triage does not have is named
      "an unknown field", never by its name: the reply chooses that name, and it can hold the guest's words. JSON that
      is not an object at all is named "reply".
    """
    if message.stop_reason != "end_turn":
        return ForAPerson(f"the reply stopped early: {message.stop_reason}")
    text = "".join(block.text for block in message.content if block.type == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return ForAPerson("the reply is not JSON")
    try:
        return Triage.model_validate(data)
    except ValidationError as error:
        fields = dict.fromkeys(field_name(problem["loc"]) for problem in error.errors())
        return ForAPerson("the reply is not a triage: " + ", ".join(fields))


def triage(client: anthropic.Anthropic, text: str) -> Triage | ForAPerson:
    """Sort one guest message. It never raises for a reply or an error from the model service.

    - The service answers with an error status: "the model service answered <status code> (<error class name>)".
    - The service cannot be reached, or does not answer in time: "the model service could not be reached".
    - Otherwise: whatever read_reply says about the reply.
    """
    try:
        message = ask(client, text)
    except anthropic.APIStatusError as error:
        return ForAPerson(f"the model service answered {error.status_code} ({type(error).__name__})")
    except anthropic.APIConnectionError:
        return ForAPerson("the model service could not be reached")
    return read_reply(message)


if __name__ == "__main__":
    client, sent = recorded_client(*(name for _, name in TONIGHT))
    for text, _ in TONIGHT:
        print(f"{text}\n    -> {triage(client, text)}")
    print(f"{len(sent)} requests, none of them over the network.")
