"""Step 2.3: when the shape still fails, with both SDKs: read why first, repair once, then hand over to a person.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play the models with the replies saved in recorded.json, through httpx2's
MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import anthropic
import httpx2
import openai
from anthropic.types import JSONOutputFormatParam, Message, TextBlockParam
from openai.types.responses import Response, ResponseFormatTextJSONSchemaConfigParam, ResponseInputParam
from pydantic import BaseModel, ConfigDict, ValidationError

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
MAX_TOKENS = 200
INSTRUCTIONS = "You sort guest messages for the front desk of the Acme Riverside Hotel."
RECORDED = Path(__file__).with_name("recorded.json")
# The note a repair adds after the guest's message. It names what was wrong, never the reply itself.
REPAIR_NOTE = "Your last reply did not keep to the schema ({reason}). Reply again, keeping to the schema."


class Triage(BaseModel):
    """A guest message sorted for the front desk of the Acme Riverside Hotel."""

    # Step 2.1's class, given: every field required, no defaults, no extra fields, nothing converted on the way in.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Literal["booking", "parking", "breakfast", "complaint", "other"]
    urgent: bool
    room_number: str | None


# The schemas each SDK's parse sends for Triage (tests/test_sdks.py checks both), sent here with create, so that the
# code reads the stop reason or the status before it validates anything.
OUTPUT_FORMAT: JSONOutputFormatParam = {"type": "json_schema", "schema": anthropic.transform_schema(Triage)}
TEXT_FORMAT: ResponseFormatTextJSONSchemaConfigParam = {
    "type": "json_schema",
    "name": "Triage",
    "strict": True,
    "schema": Triage.model_json_schema(),
}


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


@dataclass(frozen=True)
class Failed:
    """One attempt that gave no triage: why, in plain words, and whether one more request could fix it.

    `repairable` is true only when the model finished and its reply broke the schema: the reply is discarded and the
    request is made once more, with a note. A refusal, a reply cut off at the limit, or one that stopped for any other
    reason is never repaired: the same request would meet the same answer.
    """

    reason: str
    repairable: bool


# An attempt makes one request, with a repair note or with None the first time, and says what came of it.
Attempt = Callable[[str | None], Triage | Failed]


def recorded_reply(names: tuple[str, ...], sent: list[httpx2.Request]) -> httpx2.MockTransport:
    """A fake transport that answers each request with the next named reply, once, and refuses any request after the
    last. Given: nothing to write. A loop that never stops ends at the refusal instead of running for ever."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))

    def answer(request: httpx2.Request) -> httpx2.Response:
        if len(sent) == len(names):
            raise RuntimeError(f"no recorded reply left after {len(names)} requests")
        sent.append(request)
        reply = recorded[names[len(sent) - 1]]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    return httpx2.MockTransport(answer)


def recorded_anthropic(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client played by the named replies. Given: nothing to write."""
    sent: list[httpx2.Request] = []
    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=recorded_reply(names, sent)), max_retries=0
    )
    return client, sent


def recorded_openai(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client played by the named replies. Given: nothing to write."""
    sent: list[httpx2.Request] = []
    client = openai.OpenAI(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=recorded_reply(names, sent)), max_retries=0
    )
    return client, sent


def ask_anthropic(client: anthropic.Anthropic, text: str, note: str | None) -> Message:
    """One request to the Messages API: the guest's message, and the repair note as a second text block when there
    is one. Given: nothing to write."""
    content: list[TextBlockParam] = [{"type": "text", "text": text}]
    if note is not None:
        content.append({"type": "text", "text": note})
    return client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=MAX_TOKENS,
        system=INSTRUCTIONS,
        messages=[{"role": "user", "content": content}],
        output_config={"format": OUTPUT_FORMAT},
    )


def ask_openai(client: openai.OpenAI, text: str, note: str | None) -> Response:
    """One request to the Responses API: the guest's message, and the repair note as a second user turn when there is
    one. Given: nothing to write."""
    turns: ResponseInputParam = [{"role": "user", "content": text}]
    if note is not None:
        turns.append({"role": "user", "content": note})
    return client.responses.create(
        model=OPENAI_MODEL,
        instructions=INSTRUCTIONS,
        input=turns,
        max_output_tokens=MAX_TOKENS,
        store=False,
        text={"format": TEXT_FORMAT},
    )


def field_name(location: tuple[int | str, ...]) -> str:
    """How a reason names the place of one validation problem, as in step 0.2. Given: nothing to write."""
    if not location:
        return "reply"
    return str(location[0]) if location[0] in Triage.model_fields else "an unknown field"


def validate(text: str) -> Triage | Failed:
    """The text of a finished reply as a Triage, or a repairable Failed naming the fields that are wrong.

    The reason is "the reply is not a triage: <fields>", each field named once by field_name, in the order Pydantic
    reports them, joined with ", ". Text that is not JSON at all is named "reply".
    """
    try:
        return Triage.model_validate_json(text)
    except ValidationError as error:
        fields = dict.fromkeys(field_name(problem["loc"]) for problem in error.errors())
        return Failed("the reply is not a triage: " + ", ".join(fields), repairable=True)


def check_message(message: Message) -> Triage | Failed:
    """What one Messages API reply came to, read from `stop_reason` before anything is validated.

    - "refusal": Failed("the model refused"), not repairable.
    - "schema_enforcement_failed": Failed("the provider found the reply broke the schema"), repairable. The SDK's
      description of this stop reason says to discard the response; the repair asks again without it.
    - Any other stop but "end_turn": Failed("the reply stopped early: <stop_reason>"), not repairable.
    - "end_turn": validate the text of every text block, joined in order.
    """
    if message.stop_reason == "refusal":
        return Failed("the model refused", repairable=False)
    if message.stop_reason == "schema_enforcement_failed":
        return Failed("the provider found the reply broke the schema", repairable=True)
    if message.stop_reason != "end_turn":
        return Failed(f"the reply stopped early: {message.stop_reason}", repairable=False)
    return validate("".join(block.text for block in message.content if block.type == "text"))


def check_response(response: Response) -> Triage | Failed:
    """What one Responses API reply came to, read from `status` before anything is validated.

    - "incomplete": Failed("the reply is incomplete: <reason>"), the reason from `incomplete_details` or "unknown";
      not repairable.
    - Any other status but "completed": Failed("the reply did not complete: <status>"), or "unknown"; not repairable.
    - A message in the output holds a refusal part: Failed("the model refused"), not repairable.
    - Otherwise: validate `output_text`.
    """
    if response.status == "incomplete":
        details = response.incomplete_details
        reason = details.reason if details and details.reason else "unknown"
        return Failed(f"the reply is incomplete: {reason}", repairable=False)
    if response.status != "completed":
        return Failed(f"the reply did not complete: {response.status or 'unknown'}", repairable=False)
    if any(part.type == "refusal" for item in response.output if item.type == "message" for part in item.content):
        return Failed("the model refused", repairable=False)
    return validate(response.output_text)


def with_one_repair(attempt: Attempt) -> Triage | ForAPerson:
    """At most two requests for one message: the first, and one repair when the first is repairable.

    - The first attempt gives a Triage: that Triage.
    - It fails and is not repairable: ForAPerson with its reason, and no second request.
    - It fails and is repairable: one more attempt, with REPAIR_NOTE filled in with the first reason. A Triage from it
      is the answer; a failure of any kind is ForAPerson("<its reason>, after one repair"). There is never a third.
    """
    first = attempt(None)
    if isinstance(first, Triage):
        return first
    if not first.repairable:
        return ForAPerson(first.reason)
    second = attempt(REPAIR_NOTE.format(reason=first.reason))
    if isinstance(second, Triage):
        return second
    return ForAPerson(f"{second.reason}, after one repair")


def triage_with_anthropic(client: anthropic.Anthropic, text: str) -> Triage | ForAPerson:
    """Sort one message with the Messages API. Given: nothing to write."""
    return with_one_repair(lambda note: check_message(ask_anthropic(client, text, note)))


def triage_with_openai(client: openai.OpenAI, text: str) -> Triage | ForAPerson:
    """Sort one message with the Responses API. Given: nothing to write."""
    return with_one_repair(lambda note: check_response(ask_openai(client, text, note)))


if __name__ == "__main__":
    text = "Is the spa open late?"
    for names in (("broke_schema", "sorted"), ("enforcement_failed", "broke_schema"), ("refused",), ("cut_off",)):
        client, sent = recorded_anthropic(*names)
        print(f"Anthropic, {' then '.join(names)}: {triage_with_anthropic(client, text)}, requests made: {len(sent)}")
    for names in (("broke_schema", "sorted"), ("refused",), ("cut_off",)):
        other, sent = recorded_openai(*(f"openai_{name}" for name in names))
        print(f"OpenAI, {' then '.join(names)}: {triage_with_openai(other, text)}, requests made: {len(sent)}")
