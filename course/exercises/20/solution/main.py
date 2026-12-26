"""Step 2.1: a schema from a Pydantic class, sent with the Anthropic SDK, for the Acme Riverside Hotel's guest messages.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import anthropic
import httpx2
from anthropic.types import ParsedMessage
from pydantic import BaseModel, ConfigDict, ValidationError

# The model named in each request. The recorded replies answer whatever the request names.
MODEL = "claude-haiku-5-5"
# The most tokens the reply may have. A triage is a few dozen tokens; the limit stops a runaway reply.
MAX_TOKENS = 200
# No JSON in the prompt: the schema travels in the request itself, in output_config.format.
SYSTEM = "You sort guest messages for the front desk of the Acme Riverside Hotel."
RECORDED = Path(__file__).with_name("recorded.json")

# Tonight's guest messages, each with the name of the reply that recorded.json holds for it.
TONIGHT = [
    ("Can I park my car at the hotel on Friday night?", "sorted"),
    ("The heating in room 214 has been off since 6pm and my daughter is cold. Please send someone.", "urgent_room"),
    ("Is the spa open late?", "extra_field"),
    ("I'd like to add a night to my booking, please.", "cut_off"),
]


class Triage(BaseModel):
    """A guest message sorted for the front desk of the Acme Riverside Hotel."""

    # Pydantic puts the docstring above into the schema as its description, so it goes to the provider with every
    # request: it is written for the model. Notes for people go in comments, like these.
    # - intent: one of the hotel's five. urgent: true or false.
    # - room_number: the room the guest names, as text, or None when they name none. It has no default, so the schema
    #   lists it as required: the model must say null, not leave it out.
    # - extra="forbid" refuses a field the class does not have, and strict=True converts nothing on the way in: the
    #   text "true" is not read as true. frozen=True: a triage is not changed once it is read.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Literal["booking", "parking", "breakfast", "complaint", "other"]
    urgent: bool
    room_number: str | None


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


def recorded_client(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that sends nothing over the network. Given: nothing to write.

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

    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )
    return client, sent


def ask_for_triage(client: anthropic.Anthropic, text: str) -> ParsedMessage[Triage]:
    """One call to `messages.parse` for one guest message, with Triage as the `output_format`.

    It sends MODEL, MAX_TOKENS, SYSTEM and one user turn holding exactly the guest's text. The SDK turns Triage into a
    JSON schema, sends it as `output_config.format`, and reads the reply's text back into a Triage.
    """
    return client.messages.parse(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": text}],
        output_format=Triage,
    )


def read_triage(message: ParsedMessage[Triage]) -> Triage | ForAPerson:
    """The Triage in a parsed reply, or why a person must read the message.

    - `stop_reason` first: anything but "end_turn" is "the reply stopped early: <stop_reason>", even when the text
      parsed.
    - A finished reply with no `parsed_output` (no text block at all) is "the reply holds no triage".
    - Otherwise, the `parsed_output`.
    """
    if message.stop_reason != "end_turn":
        return ForAPerson(f"the reply stopped early: {message.stop_reason}")
    parsed = message.parsed_output
    if parsed is None:
        return ForAPerson("the reply holds no triage")
    return parsed


def triage(client: anthropic.Anthropic, text: str) -> Triage | ForAPerson:
    """Sort one guest message.

    `messages.parse` validates the reply's text against Triage before it returns, so a reply that does not fit raises
    Pydantic's ValidationError: that is "the reply is not a triage". Otherwise, whatever read_triage says. An error
    from the model service itself is not caught here; Module 5 decides what to do with it.
    """
    try:
        message = ask_for_triage(client, text)
    except ValidationError:
        return ForAPerson("the reply is not a triage")
    return read_triage(message)


if __name__ == "__main__":
    client, sent = recorded_client(*(name for _, name in TONIGHT))
    for text, _ in TONIGHT:
        print(f"{text}\n    -> {triage(client, text)}")
    print("The schema that left the hotel with each request:")
    print(json.dumps(json.loads(sent[0].content)["output_config"], indent=2))
