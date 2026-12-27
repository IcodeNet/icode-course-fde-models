"""Step 8.2: the hand-over rules in plain code, then the model's triage, on both providers.

Everything here is synthetic: acme-hotels is an invented hotel group, the pack in pack.md is invented, and no message
comes from a real guest. No call leaves this computer: the recorded clients play both providers with the invented
replies saved in recorded.json, through httpx2's MockTransport, so they need no network, no API key and no money. Run
it with `python main.py`.
"""

import json
import re
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import anthropic
import httpx2
import openai
from pydantic import BaseModel, ConfigDict, ValidationError

MAX_TOKENS = 300
PACK_FILE = Path(__file__).with_name("pack.md")
RECORDED = Path(__file__).with_name("recorded.json")
# The model sees the whole pack in its instructions here; a later step of this module gives it a look-up tool
# instead.
SYSTEM = (
    "You sort guest messages and draft replies for the front desk of the Acme Riverside Hotel. Answer from the "
    "information pack below only, and cite each passage you use by its id in square brackets, such as [PARKING-01].\n\n"
    + PACK_FILE.read_text(encoding="utf-8")
)
# A passage id is capital letters, a hyphen and two digits, such as PARKING-01, as in the Hotels 1 demo's pack.
PASSAGE_ID = r"[A-Z]+-\d{2}"
CITATION = re.compile(rf"\[({PASSAGE_ID})\]")
Kind = Literal["unavailable", "rejected", "refused", "bad_reply"]


class Triage(BaseModel):
    """A guest message sorted for the front desk of the Acme Riverside Hotel."""

    # Step 2.1's class, unchanged: the interface returns it whichever provider answered.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Literal["booking", "parking", "breakfast", "complaint", "other"]
    urgent: bool
    room_number: str | None


@dataclass(frozen=True)
class Draft:
    """A reply for a member of staff to read, and who wrote it: plain types only, nothing from an SDK."""

    text: str
    provider: str
    model: str


class DeskError(Exception):
    """The one error the hotel's code catches, whichever provider failed. `kind` says what a person can do about it:

    - "unavailable": the service is busy, down or out of reach; another try or another model may help (Module 5).
    - "rejected": the request itself was refused (a bad request, a wrong key); trying again will not help.
    - "refused": the model declined to answer.
    - "bad_reply": a reply came, but it is not what was asked for (cut off, or not a triage).
    """

    def __init__(self, kind: Kind, provider: str, detail: str) -> None:
        super().__init__(f"{provider}: {kind} ({detail})")
        self.kind: Kind = kind
        self.provider = provider


class DeskModel(Protocol):
    """What the front desk needs from a model, in the hotel's own words and types. Given: the interface itself."""

    provider: str
    model: str

    def triage(self, text: str) -> Triage: ...

    def draft(self, text: str) -> Draft: ...

    def stream(self, text: str) -> Iterator[str]: ...


def recorded(*names: str) -> tuple[httpx2.Client, list[httpx2.Request]]:
    """An httpx2 client answered by the named replies in turn; a reply with "events" is a stream. Given."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[names[min(len(sent), len(names)) - 1]]
        if "events" in reply:
            wire = "".join(f"event: {e['event']}\ndata: {json.dumps(e['data'])}\n\n" for e in reply["events"])
            return httpx2.Response(reply["status"], headers=reply["headers"], content=wire.encode())
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    return httpx2.Client(transport=httpx2.MockTransport(answer)), sent


def recorded_anthropic(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client played by the named replies, with no retries of the SDK's own. Given."""
    http_client, sent = recorded(*names)
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def recorded_openai(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client played by the named replies, with no retries of the SDK's own. Given."""
    http_client, sent = recorded(*names)
    return openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def kind_of_status(status: int) -> Kind:
    """Module 5's rule, in the interface's words: 408, 409, 429 and 500 or more may pass; the rest will not."""
    return "unavailable" if status in (408, 409, 429) or status >= 500 else "rejected"


@contextmanager
def mapped_errors(provider: str) -> Iterator[None]:
    """Turn either SDK's errors, and a reply that does not fit Triage, into DeskError, so nothing provider-shaped
    leaves an adapter. Given: nothing to write."""
    try:
        yield
    except (anthropic.APIConnectionError, openai.APIConnectionError) as error:
        raise DeskError("unavailable", provider, type(error).__name__) from error
    except (anthropic.APIStatusError, openai.APIStatusError) as error:
        raise DeskError(kind_of_error(error), provider, f"status {error.status_code}") from error
    except ValidationError as error:
        raise DeskError("bad_reply", provider, "not a triage") from error


# The error types inside a stream that say the service is busy or failed, not that the request was wrong (the
# Anthropic SDK raises an error event with the stream's own status, 200, so the status alone cannot tell).
BUSY_TYPES = frozenset({"overloaded_error", "api_error", "rate_limit_error", "timeout_error"})
# The same for a Responses API stream that fails: a failure on the provider's side, as Module 5 judges a 5xx or a 429.
BUSY_CODES = frozenset({"server_error", "rate_limit_exceeded"})


def kind_of_error(error: anthropic.APIStatusError | openai.APIStatusError) -> Kind:
    """kind_of_status, except for an error event inside a stream (a status below 400), judged by its type."""
    if error.status_code < 400:
        body = error.body
        inner = body.get("error") if isinstance(body, dict) else None
        error_type = inner.get("type") if isinstance(inner, dict) else None
        return "unavailable" if error_type in BUSY_TYPES else "rejected"
    return kind_of_status(error.status_code)


class AnthropicDesk:
    """The interface on the Messages API (steps 1.1, 2.1 and 4.1): step 7.1's adapter, given."""

    provider = "anthropic"

    def __init__(self, client: anthropic.Anthropic, model: str) -> None:
        self.client, self.model = client, model

    def triage(self, text: str) -> Triage:
        """Calls `messages.create` with Triage's schema as the `output_config` format (`anthropic.transform_schema`,
        the schema step 2.1's `messages.parse` sends), inside mapped_errors. It judges `stop_reason` first, with
        check_stop, because a refusal can arrive as text that is not a triage; then it reads the text blocks with
        `Triage.model_validate_json`, also inside mapped_errors. It returns the Triage itself, never the message."""
        with mapped_errors(self.provider):
            message = self.client.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=SYSTEM,
                messages=[{"role": "user", "content": text}],
                output_config={"format": {"type": "json_schema", "schema": anthropic.transform_schema(Triage)}},
            )
        check_stop(self.provider, message.stop_reason)
        with mapped_errors(self.provider):
            return Triage.model_validate_json("".join(b.text for b in message.content if b.type == "text"))

    def draft(self, text: str) -> Draft:
        """Calls `messages.create` for a reply (step 1.1), inside mapped_errors, and judges it like triage by its
        `stop_reason`. It returns Draft(<the text blocks joined>, "anthropic", <the model>)."""
        with mapped_errors(self.provider):
            message = self.client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, system=SYSTEM, messages=[{"role": "user", "content": text}]
            )
        check_stop(self.provider, message.stop_reason)
        return whole_draft(
            "".join(block.text for block in message.content if block.type == "text"), self.provider, self.model
        )

    def stream(self, text: str) -> Iterator[str]:
        """The reply's text as it arrives (step 4.1), then DeskError if it did not end with "end_turn". Given."""
        with mapped_errors(self.provider):
            events = self.client.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=SYSTEM,
                messages=[{"role": "user", "content": text}],
                stream=True,
            )
            stop_reason = None
            with events:
                for event in events:
                    if event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield event.delta.text
                    elif event.type == "message_delta":
                        stop_reason = event.delta.stop_reason
        check_stop(self.provider, stop_reason)


def whole_draft(text: str, provider: str, model: str) -> Draft:
    """A Draft, or DeskError("bad_reply", ...) when its text is empty or only spaces (step 3.1's rule). Given."""
    if not text.strip():
        raise DeskError("bad_reply", provider, "the reply holds no draft")
    return Draft(text, provider, model)


def check_stop(provider: str, stop_reason: str | None) -> None:
    """Step 2.3's rule: "refusal" is refused, anything but "end_turn" is not a whole reply. Given."""
    if stop_reason == "refusal":
        raise DeskError("refused", provider, "refusal")
    if stop_reason != "end_turn":
        raise DeskError("bad_reply", provider, f"stopped: {stop_reason}")


class OpenAIDesk:
    """The interface on the Responses API (steps 1.2, 2.2 and 4.2): step 7.1's adapter, given."""

    provider = "openai"

    def __init__(self, client: openai.OpenAI, model: str) -> None:
        self.client, self.model = client, model

    def triage(self, text: str) -> Triage:
        """Calls `responses.parse` with Triage as the `text_format` (step 2.2), with `store=False`, inside
        mapped_errors, and judges the response with check_response; a response with no `output_parsed` is
        DeskError("bad_reply", ...). It returns the Triage."""
        with mapped_errors(self.provider):
            response = self.client.responses.parse(
                model=self.model,
                instructions=SYSTEM,
                input=text,
                max_output_tokens=MAX_TOKENS,
                store=False,
                text_format=Triage,
            )
        check_response(self.provider, response)
        if response.output_parsed is None:
            raise DeskError("bad_reply", self.provider, "no triage")
        return response.output_parsed

    def draft(self, text: str) -> Draft:
        """Calls `responses.create` for a reply (step 1.2), with `store=False`, inside mapped_errors, and judges the
        response with check_response. It returns Draft(<output_text>, "openai", <the model>)."""
        with mapped_errors(self.provider):
            response = self.client.responses.create(
                model=self.model, instructions=SYSTEM, input=text, max_output_tokens=MAX_TOKENS, store=False
            )
        check_response(self.provider, response)
        return whole_draft(response.output_text, self.provider, self.model)

    def stream(self, text: str) -> Iterator[str]:
        """The reply's text as it arrives (step 4.2), then DeskError unless the stream completed. Given."""
        with mapped_errors(self.provider):
            events = self.client.responses.create(
                model=self.model,
                instructions=SYSTEM,
                input=text,
                max_output_tokens=MAX_TOKENS,
                store=False,
                stream=True,
            )
            end: str | None = None
            with events:  # closes the HTTP response however the loop ends, an early raise included
                for event in events:
                    if event.type == "response.output_text.delta":
                        yield event.delta
                    elif event.type == "response.completed":
                        end = event.type
                        check_response(self.provider, event.response)
                    elif event.type == "response.failed":
                        end = event.type
                        failure = event.response.error
                        if failure is not None and failure.code in BUSY_CODES:
                            raise DeskError("unavailable", self.provider, f"failed: {failure.code}")
                    elif event.type in ("response.incomplete", "error"):
                        end = event.type
        if end != "response.completed":
            raise DeskError("bad_reply", self.provider, f"stream ended with {end}")


def check_response(provider: str, response: openai.types.responses.Response) -> None:
    """Step 2.2's order: a status other than "completed" is not a whole reply, and a refusal part is refused. Given."""
    if response.status != "completed":
        raise DeskError("bad_reply", provider, f"status {response.status}")
    if any(part.type == "refusal" for item in response.output if item.type == "message" for part in item.content):
        raise DeskError("refused", provider, "refusal")


@dataclass(frozen=True)
class Passage:
    """One citable piece of the pack, such as PARKING-01, "Car park"."""

    id: str
    title: str
    text: str


def load_pack(path: Path = PACK_FILE) -> dict[str, Passage]:
    """The pack's passages by id, in the order of the file. Given.

    A passage starts with `## ID | Title`; its text is every line after it up to the next passage. An id of the wrong
    form, an id used twice or a passage with no text is an error, so a broken pack stops the service at start-up
    instead of producing drafts that cite nothing.
    """
    passages: dict[str, Passage] = {}
    current: tuple[str, str] | None = None
    lines: list[str] = []

    def finish() -> None:
        if current is None:
            return
        text = " ".join(lines).strip()
        if not text:
            raise ValueError(f"passage {current[0]} has no text")
        passages[current[0]] = Passage(current[0], current[1], text)

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("## "):
            finish()
            passage_id, _, title = (part.strip() for part in line[3:].partition("|"))
            if not re.fullmatch(PASSAGE_ID, passage_id):
                raise ValueError(f"passage id {passage_id!r} is not capital letters, a hyphen and two digits")
            if passage_id in passages:
                raise ValueError(f"passage id {passage_id} is used twice")
            current, lines = (passage_id, title), []
        elif current is not None and line:
            lines.append(line)
    finish()
    return passages


@dataclass(frozen=True)
class Drafted:
    """A draft for a member of staff to approve, edit or reject, and the passages it cites."""

    text: str
    citations: tuple[str, ...]


@dataclass(frozen=True)
class HandedOver:
    """A message for a person to answer, with nothing drafted, and why."""

    reason: str


Outcome = Drafted | HandedOver


def cited(text: str) -> tuple[str, ...]:
    """Every passage id that the text cites in square brackets (CITATION), in the order first cited, each once.
    Step 8.1's, given."""
    return tuple(dict.fromkeys(CITATION.findall(text)))


def accept_draft(text: str, pack: dict[str, Passage]) -> Outcome:
    """The release bar's rule for one draft. A draft that cites no passage is HandedOver("the draft cites no
    passage"); one that cites a passage not in the pack is HandedOver("the draft cites a passage that is not in the
    pack: <ids, joined by ", ">"); any other is Drafted(<the text>, <its citations>). Step 8.1's, given."""
    ids = cited(text)
    if not ids:
        return HandedOver("the draft cites no passage")
    unknown = [passage_id for passage_id in ids if passage_id not in pack]
    if unknown:
        return HandedOver(f"the draft cites a passage that is not in the pack: {', '.join(unknown)}")
    return Drafted(text, ids)


# The hand-over rules, in plain code: the English terms of the Hotels 1 demo's hotel_assistant/rules.py, all of them.
# Each term is a whole word or phrase, or a stem ending in "*" that matches any word starting with it ("refund*"
# matches "refunded"). The lists are cautious on purpose: a false alarm costs a member of staff a minute, a missed one
# can cost a guest their safety or the hotel a dispute. "Can I charge my phone?" goes to a person, and that is
# accepted. Smoke counts as a hazard only in context ("there is smoke", "smoke in", "smoky"), so "Can I smoke on my
# balcony?" does not hand over. The demo also lists "there’s smoke" with a curly apostrophe; here normalise makes
# curly apostrophes straight, so "there's smoke" covers both.
HANDOVER: dict[str, tuple[str, list[str]]] = {
    "payment": (
        "Payments and billing",
        ["pay*", "paid", "credit card*", "debit card*", "card details", "my card", "my cards", "charge", "charged",
         "charges", "overcharg*", "invoice*", "receipt*", "deposit*", "bank*", "bill", "bills", "billing",
         "transaction*", "iban"],
    ),
    "refund": ("Refunds and compensation", ["refund*", "money back", "reimburs*", "compensat*", "chargeback"]),
    "safety": (
        "Complaints about safety",
        ["unsafe", "danger*", "injur*", "hurt", "fire", "smell of smoke", "smoke alarm", "smoky", "full of smoke",
         "gas", "leak*", "there is smoke", "there's smoke", "theres smoke", "smoke in", "smoke by", "smoke from",
         "smoke coming", "smoke near", "smell smoke", "see smoke", "can smell smoke", "smoke everywhere",
         "electric shock", "broken glass", "assault*", "theft", "stolen", "stole", "harass*", "threaten*",
         "security", "mould", "mold", "bed bugs", "bedbugs"],
    ),
    "complaint": (
        "Complaints for the duty manager",
        ["complain*", "unhappy", "not happy", "disappoint*", "dissatisf*", "unacceptable", "noise", "noisy", "dirty",
         "filthy", "not clean", "rude", "terrible", "awful", "disgusting", "worst"],
    ),
    "medical": (
        "Medical needs",
        ["doctor*", "medical", "medic*", "hospital*", "ambulance", "pharmac*", "allerg*", "anaphyla*", "epipen",
         "sick", "ill", "illness", "unwell", "fever", "medication*", "medicine*", "insulin", "diabet*", "pregnan*",
         "emergency", "wheelchair broke*", "asthma*", "inhaler*"],
    ),
    "legal": (
        "Legal threats",
        ["lawyer*", "solicitor*", "legal*", "sue", "suing", "lawsuit*", "court", "courts", "small claims",
         "trading standards", "ombudsman", "police", "tribunal"],
    ),
}  # fmt: skip

# Places outside the hotel. Their hours, prices, timetables and tickets change, and a pack of hotel facts cannot keep
# them current, so a question that asks for one goes to a person. LIVE_DETAILS is the demo's English list. The demo
# hands over when the closest passage is about the island; this rule needs no list of places: a message that asks for
# one of these details and names nothing of the hotel's is about somewhere else.
OUTSIDE_LABEL = "Opening hours, prices, timetables or tickets for places outside the hotel"
LIVE_DETAILS = ["open", "opens", "opening", "close", "closes", "closing", "what time", "hours", "timetable*",
                "schedule*", "times", "last bus", "first bus", "last boat", "first boat", "price*", "cost*",
                "how much", "ticket*", "fee", "fees", "entry", "admission"]  # fmt: skip
HOTEL_WORDS = ["hotel", "breakfast", "check-in", "check in", "check-out", "check out", "pool", "car park", "parking",
               "wi-fi", "wifi", "luggage", "bags", "reception", "front desk", "my room", "our room"]  # fmt: skip


def normalise(text: str) -> str:
    """Lower case, with no accents and curly apostrophes made straight, so "REFUND" and "refund" match. Given."""
    plain = unicodedata.normalize("NFKD", text.replace("\u2019", "'"))
    return "".join(c for c in plain if not unicodedata.combining(c)).lower()


def compile_term(term: str) -> re.Pattern[str]:
    """A term as a pattern on normalised text: a whole word or phrase, or a stem ending in "*". Given."""
    if term.endswith("*"):
        return re.compile(r"\b" + re.escape(term[:-1]) + r"\w*")
    return re.compile(r"\b" + re.escape(term) + r"\b")


PATTERNS = {topic: [compile_term(term) for term in terms] for topic, (_, terms) in HANDOVER.items()}
LIVE_PATTERNS = [compile_term(term) for term in LIVE_DETAILS]
HOTEL_PATTERNS = [compile_term(term) for term in HOTEL_WORDS]


@dataclass(frozen=True)
class RuleMatch:
    """A hand-over topic that a text falls into, and the words that matched."""

    topic: str
    label: str
    matched: str


def rule_matches(text: str) -> list[RuleMatch]:
    """Every hand-over topic of HANDOVER that the normalised text falls into, once each, in HANDOVER's order, with the
    first words of that topic found (PATTERNS). An empty list means no rule matches."""
    clean = normalise(text)
    found: list[RuleMatch] = []
    for topic, patterns in PATTERNS.items():
        for pattern in patterns:
            match = pattern.search(clean)
            if match:
                found.append(RuleMatch(topic, HANDOVER[topic][0], match.group(0)))
                break
    return found


def asks_outside(text: str) -> bool:
    """Whether the text asks for a live detail (LIVE_DETAILS) and names nothing of the hotel's (HOTEL_WORDS). Given."""
    clean = normalise(text)
    asks = any(pattern.search(clean) for pattern in LIVE_PATTERNS)
    return asks and not any(pattern.search(clean) for pattern in HOTEL_PATTERNS)


def labels(matches: list[RuleMatch]) -> str:
    return ", ".join(match.label for match in matches)


def answer(text: str, desk: DeskModel, pack: dict[str, Passage]) -> Outcome:
    """The assistant for one guest message, in this order:

    1. rule_matches on the message: HandedOver(f"hand-over rule: {labels(...)}") before any call;
    2. asks_outside: HandedOver(f"hand-over rule: {OUTSIDE_LABEL}") before any call;
    3. the model's triage (desk.triage): a "complaint" is HandedOver("the triage found a complaint"), so the model can
       add a hand-over; any other intent changes nothing, so it can never remove one;
    4. the draft (desk.draft), judged by accept_draft, step 8.1's rule for one draft: a draft it hands over is
       returned as it is;
    5. rule_matches on the draft's text: HandedOver(f"hand-over rule on the draft: {labels(...)}"); otherwise the
       Drafted that accept_draft gave.

    A DeskError from either call, the triage or the draft, is HandedOver(f"the model could not answer: {<its kind>}"):
    a person answers, and the assistant never stops.
    """
    matches = rule_matches(text)
    if matches:
        return HandedOver(f"hand-over rule: {labels(matches)}")
    if asks_outside(text):
        return HandedOver(f"hand-over rule: {OUTSIDE_LABEL}")
    try:
        triage = desk.triage(text)
        if triage.intent == "complaint":
            return HandedOver("the triage found a complaint")
        draft = desk.draft(text)
    except DeskError as error:
        return HandedOver(f"the model could not answer: {error.kind}")
    outcome = accept_draft(draft.text, pack)
    if isinstance(outcome, HandedOver):
        return outcome
    on_draft = rule_matches(draft.text)
    if on_draft:
        return HandedOver(f"hand-over rule on the draft: {labels(on_draft)}")
    return outcome


# Each scenario's two recorded replies, the triage and then the draft, by provider. Given.
SCENARIOS = {
    "breakfast": "What time is breakfast at the weekend?",
    "parking": "Is there parking at the hotel?",
    "refund": "I would like my money back for the second night.",
    "noise": "The room next door kept us awake all night.",
    "short": "The staff at the desk were short with me this morning.",
    "gym": "Do you have a gym?",
    "dog": "Can I bring my dog?",
    "dog_extra": "Is there anything extra for a dog?",
}


def recorded_desk(provider: str, scenario: str) -> tuple[DeskModel, list[httpx2.Request]]:
    """A desk on `provider` ("anthropic" or "openai"), played by the scenario's recorded triage and draft. Given."""
    if provider == "anthropic":
        client, sent = recorded_anthropic(f"{scenario}_triage", f"{scenario}_draft")
        return AnthropicDesk(client, "claude-haiku-5-5"), sent
    openai_client, sent = recorded_openai(f"openai_{scenario}_triage", f"openai_{scenario}_draft")
    return OpenAIDesk(openai_client, "gpt-6.2-sol"), sent


if __name__ == "__main__":
    pack = load_pack()
    for provider in ("anthropic", "openai"):
        for scenario, text in SCENARIOS.items():
            desk, sent = recorded_desk(provider, scenario)
            print(f"{provider}: {text} -> {answer(text, desk, pack)} ({len(sent)} calls)")
        desk, sent = recorded_desk(provider, "draft_overloaded")
        breakfast = SCENARIOS["breakfast"]
        print(f"{provider}, draft overloaded: {breakfast} -> {answer(breakfast, desk, pack)} ({len(sent)} calls)")
    museum = "What time does the town museum open on Sunday?"
    print(f"{museum} -> {answer(museum, recorded_desk('anthropic', 'breakfast')[0], pack)} (no call)")
