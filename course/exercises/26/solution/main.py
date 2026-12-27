"""Step 2.4: rules the schema cannot hold, checked by Pydantic validators with the hotel's own facts passed in.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message, room or date comes from a real
guest. No call leaves this computer: `recorded_client` plays the model with the replies saved in recorded.json,
through httpx2's MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import anthropic
import httpx2
from anthropic.types import JSONOutputFormatParam, Message
from pydantic import BaseModel, ConfigDict, ValidationError, ValidationInfo, field_validator

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 200
SYSTEM = "You sort guest messages for the front desk of the Acme Riverside Hotel."
RECORDED = Path(__file__).with_name("recorded.json")


@dataclass(frozen=True)
class HotelFacts:
    """What the hotel knows and the model does not: its rooms, and today's date where the hotel is.

    The code passes them in as the validation context. Nothing in a reply can change them.
    """

    rooms: frozenset[str]
    today: date


# The Acme Riverside Hotel's rooms: 101 to 112, 201 to 214 and 301 to 308. Every one is invented.
ROOMS = frozenset(
    [f"1{n:02d}" for n in range(1, 13)] + [f"2{n:02d}" for n in range(1, 15)] + [f"3{n:02d}" for n in range(1, 9)]
)
# A fixed day for the examples, so they give the same answer whenever they run. The service passes the real date.
TONIGHT = HotelFacts(rooms=ROOMS, today=date(2027, 1, 15))


def hotel_facts(info: ValidationInfo) -> HotelFacts:
    """The HotelFacts passed in as the validation context. Given: nothing to write.

    It raises ValueError when there are none, so a validator never passes a value it could not check: a Triage read
    without the hotel's facts is refused, never trusted.
    """
    if not isinstance(info.context, HotelFacts):
        raise ValueError("no hotel facts to check against")
    return info.context


class Triage(BaseModel):
    """A guest message sorted for the front desk of the Acme Riverside Hotel."""

    # Step 2.1's class, with one more field: stay_date, the day the guest asks about, or None. The schema can say that
    # room_number is text and stay_date a date; it cannot say which rooms exist or what day it is.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Literal["booking", "parking", "breakfast", "complaint", "other"]
    urgent: bool
    room_number: str | None
    stay_date: date | None

    @field_validator("room_number")
    @classmethod
    def room_exists(cls, room: str | None, info: ValidationInfo) -> str | None:
        """A room the guest names must be one of the hotel's rooms, from the facts passed in; None passes.

        Raise ValueError("not one of the hotel's rooms") for any other room, however much it looks like one.
        """
        if room is None:
            return room
        if room not in hotel_facts(info).rooms:
            raise ValueError("not one of the hotel's rooms")
        return room

    @field_validator("stay_date")
    @classmethod
    def not_past(cls, day: date | None, info: ValidationInfo) -> date | None:
        """A day the guest asks about must be today or later, by the facts passed in; None passes.

        Raise ValueError("in the past") for an earlier day. Today comes from the facts, never from the computer's clock.
        """
        if day is None:
            return day
        if day < hotel_facts(info).today:
            raise ValueError("in the past")
        return day


# The schema messages.parse would send for Triage. The validators are code, so they are not in it.
OUTPUT_FORMAT: JSONOutputFormatParam = {"type": "json_schema", "schema": anthropic.transform_schema(Triage)}


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


def recorded_client(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that sends nothing over the network. Given: nothing to write."""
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


def ask(client: anthropic.Anthropic, text: str) -> Message:
    """One request with Triage's schema, made with create so the stop reason is read first (step 2.3). Given."""
    return client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": text}],
        output_config={"format": OUTPUT_FORMAT},
    )


def field_name(location: tuple[int | str, ...]) -> str:
    """How a reason names the place of one validation problem, as in step 0.2. Given: nothing to write."""
    if not location:
        return "reply"
    return str(location[0]) if location[0] in Triage.model_fields else "an unknown field"


def read_triage(message: Message, facts: HotelFacts) -> Triage | ForAPerson:
    """A Triage from one reply, checked against the hotel's facts, or why a person must read the message.

    - `stop_reason` first: anything but "end_turn" is "the reply stopped early: <stop_reason>".
    - Then the text of every text block, joined, validated with `facts` as the context.
    - A reply that does not validate is "the reply is not a triage: <fields>", each field named once by field_name,
      in the order Pydantic reports them, joined with ", ". Only field names: never a value from the reply.
    """
    if message.stop_reason != "end_turn":
        return ForAPerson(f"the reply stopped early: {message.stop_reason}")
    text = "".join(block.text for block in message.content if block.type == "text")
    try:
        return Triage.model_validate_json(text, context=facts)
    except ValidationError as error:
        fields = dict.fromkeys(field_name(problem["loc"]) for problem in error.errors())
        return ForAPerson("the reply is not a triage: " + ", ".join(fields))


def schema_of(model: type[BaseModel]) -> dict[str, Any]:
    """The schema Anthropic's SDK sends for a class. Given: nothing to write."""
    return anthropic.transform_schema(model)


if __name__ == "__main__":
    for text, name in [
        ("The heating in room 214 is off. Please send someone.", "real_room"),
        ("The heating in room 999 is off. Please send someone.", "no_such_room"),
        ("Can I add the night of 10 January to my booking?", "past_date"),
        ("Can I add the night of 20 January to my booking?", "future_date"),
    ]:
        client, _ = recorded_client(name)
        print(f"{text}\n    -> {read_triage(ask(client, text), TONIGHT)}")
    print("What the schema says about the room and the date:")
    print(json.dumps({key: schema_of(Triage)["properties"][key] for key in ("room_number", "stay_date")}))
