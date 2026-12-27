"""Step 7.4: a free local model with Ollama, behind the same interface, and measured against a hosted one.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded client plays Ollama with the replies saved in recorded.json, through httpx's
MockTransport (the Ollama client is built on httpx), so the tests need no Ollama, no network and no money. Run it with
`python main.py`.
"""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import httpx
import ollama
from pydantic import BaseModel, ConfigDict, ValidationError

MAX_TOKENS = 300
SYSTEM = "You sort guest messages and draft replies for the front desk of the Acme Riverside Hotel."
# Ollama answers on this computer at its own default port, 11434, as in step 1.3 and `npm run local-model`.
OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "llama3.2"
RECORDED = Path(__file__).with_name("recorded.json")
RECORDED_SET = Path(__file__).with_name("recorded_set.json")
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


def kind_of_status(status: int) -> Kind:
    """Module 5's rule, in the interface's words: 408, 409, 429 and 500 or more may pass; the rest will not."""
    return "unavailable" if status in (408, 409, 429) or status >= 500 else "rejected"


Make = Callable[[str], DeskModel]
TEXT = "The car park barrier is stuck and I cannot get out."
SORTED = Triage(intent="parking", urgent=True, room_number=None)
# The interface's promises, by name: the contract. Each rule plays one scenario.
RULES = {
    "triage returns a Triage": "triaged",
    "draft returns a Draft of plain text": "drafted",
    "stream yields plain text": "streamed",
    "a busy service is unavailable": "overloaded",
    "a wrong key is rejected": "unauthorized",
    "a refusal is refused": "refused",
    "a cut-off reply is a bad reply": "cut_off",
    "a reply that is not a triage is a bad reply": "not_a_triage",
    "a stream that fails raises our error": "stream_fails",
    "an empty reply is a bad reply": "empty",
}


def recorded_ollama(*names: str) -> tuple[ollama.Client, list[httpx.Request]]:
    """An Ollama client answered by the named replies in turn; a reply with "lines" is a stream, one JSON object a
    line, as Ollama sends it. Given: nothing to write."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        reply = replies[names[min(len(sent), len(names)) - 1]]
        if "lines" in reply:
            content = "".join(json.dumps(line) + "\n" for line in reply["lines"])
            return httpx.Response(reply["status"], headers=reply["headers"], content=content.encode())
        return httpx.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    return ollama.Client(host=OLLAMA_URL, transport=httpx.MockTransport(answer)), sent


@contextmanager
def ollama_errors(provider: str) -> Iterator[None]:
    """Turn the Ollama client's errors into DeskError. Given: nothing to write.

    Ollama 0.6.5's client turns a failed connection into the built-in ConnectionError only for a request that is not
    a stream; a stream that cannot connect, a timeout, or a connection that breaks halfway through a reply raise
    httpx's own errors, all kinds of `httpx.TransportError`. Both mean Ollama could not be reached or did not answer:
    "unavailable". A reply that arrives but is not JSON (a body, or a line of a stream) makes the client raise
    `json.JSONDecodeError`: "bad_reply". A reply that is JSON of the wrong shape (a `content` that is a number, say)
    makes the client's own Pydantic models raise `pydantic.ValidationError`: "bad_reply" too. It raises
    `ollama.ResponseError`, with the HTTP status, when it answers with an error (and a status of -1 for an error
    inside a stream).
    """
    try:
        yield
    except (ConnectionError, httpx.TransportError) as error:
        raise DeskError("unavailable", provider, type(error).__name__) from error
    except json.JSONDecodeError as error:
        raise DeskError("bad_reply", provider, "the reply is not JSON") from error
    except ValidationError as error:
        raise DeskError("bad_reply", provider, "the reply is not in Ollama's shape") from error
    except ollama.ResponseError as error:
        raise DeskError(kind_of_status(error.status_code), provider, f"status {error.status_code}") from error


def check_done(provider: str, done_reason: str | None) -> None:
    """Ollama's `done_reason`: "stop" is a whole reply, and anything else ("length" among them) is not. Given."""
    if done_reason != "stop":
        raise DeskError("bad_reply", provider, f"done: {done_reason}")


class OllamaDesk:
    """The interface on a local model, through the Ollama Python client."""

    provider = "ollama"

    def __init__(self, client: ollama.Client, model: str = MODEL) -> None:
        self.client, self.model = client, model

    def messages(self, text: str) -> list[dict[str, str]]:
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]

    def triage(self, text: str) -> Triage:
        """`client.chat` with the model, the messages, `format=Triage.model_json_schema()` and
        `options={"num_predict": MAX_TOKENS}`, inside ollama_errors, judged by check_done. Then validate the
        message's `content` with `Triage.model_validate_json`: a ValidationError is DeskError("bad_reply", ...).
        Asking for the schema is not a promise that the reply keeps it."""
        with ollama_errors(self.provider):
            response = self.client.chat(
                model=self.model,
                messages=self.messages(text),
                format=Triage.model_json_schema(),
                options={"num_predict": MAX_TOKENS},
            )
        check_done(self.provider, response.done_reason)
        try:
            return Triage.model_validate_json(response.message.content or "")
        except ValidationError as error:
            raise DeskError("bad_reply", self.provider, "not a triage") from error

    def draft(self, text: str) -> Draft:
        """`client.chat` with the model, the messages and the same options, inside ollama_errors, judged by
        check_done. Return Draft(<the message's content>, "ollama", <the model>), or DeskError("bad_reply", ...) when
        that content is empty or only spaces."""
        with ollama_errors(self.provider):
            response = self.client.chat(
                model=self.model, messages=self.messages(text), options={"num_predict": MAX_TOKENS}
            )
        check_done(self.provider, response.done_reason)
        text = response.message.content or ""
        if not text.strip():
            raise DeskError("bad_reply", self.provider, "the reply holds no draft")
        return Draft(text, self.provider, self.model)

    def stream(self, text: str) -> Iterator[str]:
        """The reply's text as it arrives, from `client.chat(..., stream=True)`, then check_done. Given."""
        done_reason = None
        with ollama_errors(self.provider):
            for part in self.client.chat(
                model=self.model, messages=self.messages(text), options={"num_predict": MAX_TOKENS}, stream=True
            ):
                if part.message.content:
                    yield part.message.content
                if part.done:
                    done_reason = part.done_reason
        check_done(self.provider, done_reason)


# Step 7.2's scenarios, as Ollama plays them. A local model gives no refusal signal of its own, so "refused" plays an
# ordinary answer: the contract shows that gap instead of hiding it.
SCENARIOS = {
    "triaged": "triaged",
    "drafted": "drafted",
    "streamed": "streamed",
    "overloaded": "busy",
    "unauthorized": "forbidden",
    "refused": "drafted",
    "cut_off": "cut_off",
    "not_a_triage": "not_a_triage",
    "stream_fails": "stream_fails",
    "empty": "empty_draft",
}


def ollama_scenario(name: str) -> DeskModel:
    """An OllamaDesk played in one of step 7.2's scenarios. Given."""
    client, _ = recorded_ollama(SCENARIOS[name])
    return OllamaDesk(client)


@dataclass(frozen=True)
class Case:
    """One invented guest message of the step's recorded set, and the triage a person gave it. Given."""

    text: str
    expected: Triage


@dataclass(frozen=True)
class Score:
    """How a desk did on the recorded set: the same triage as the person's, a different one, and no triage at all."""

    agreed: int
    wrong: int
    failed: int

    @property
    def total(self) -> int:
        return self.agreed + self.wrong + self.failed


def score(desk: DeskModel, cases: list[Case]) -> Score:
    """Triage every case with the desk. A Triage equal to the case's `expected` is agreed, any other Triage is wrong,
    and a DeskError is failed: every case counts once, and nothing stops the count."""
    agreed = wrong = failed = 0
    for case in cases:
        try:
            triage = desk.triage(case.text)
        except DeskError:
            failed += 1
            continue
        if triage == case.expected:
            agreed += 1
        else:
            wrong += 1
    return Score(agreed, wrong, failed)


def recorded_set() -> list[tuple[Case, str, str]]:
    """The step's recorded set: each case, with the name of the local model's recorded reply to it in recorded.json
    and the hosted model's recorded triage. Given."""
    data = json.loads(RECORDED_SET.read_text(encoding="utf-8"))["cases"]
    return [(Case(i["text"], Triage.model_validate(i["expected"])), i["local"], i["hosted"]) for i in data]


class HostedTriage:
    """The hosted model's recorded triages of the set, in order, as a desk that only sorts. Given."""

    provider, model = "anthropic", "claude-haiku-5-5"

    def __init__(self, replies: list[str]) -> None:
        self.replies = iter(replies)

    def triage(self, text: str) -> Triage:
        try:
            return Triage.model_validate_json(next(self.replies))
        except ValidationError as error:
            raise DeskError("bad_reply", self.provider, "not a triage") from error

    def draft(self, text: str) -> Draft:
        raise DeskError("rejected", self.provider, "this stand-in only sorts")

    def stream(self, text: str) -> Iterator[str]:
        raise DeskError("rejected", self.provider, "this stand-in only sorts")


def compare() -> tuple[Score, Score]:
    """The local model's score and the hosted model's, on the same recorded set. Given."""
    rows = recorded_set()
    cases = [case for case, _, _ in rows]
    client, _ = recorded_ollama(*(local for _, local, _ in rows))
    return score(OllamaDesk(client), cases), score(HostedTriage([hosted for _, _, hosted in rows]), cases)


def raises_kind(call: Callable[[], object], kind: Kind | None) -> bool:
    """Step 7.2's contract, unchanged: whether `call()` raises a DeskError of `kind` (of any kind when `kind` is
    None), and nothing else. Given."""
    try:
        call()
    except DeskError as error:
        return kind is None or error.kind == kind
    except Exception:
        return False
    return False


def kept(rule: str, make: Make) -> bool:
    """Step 7.2's contract, unchanged: whether a desk keeps one rule of RULES. Given."""
    try:
        desk = make(RULES[rule])
        if rule == "triage returns a Triage":
            triage = desk.triage(TEXT)
            return type(triage) is Triage and triage == SORTED
        if rule == "draft returns a Draft of plain text":
            draft = desk.draft(TEXT)
            return (
                type(draft) is Draft
                and type(draft.text) is str
                and bool(draft.text)
                and (draft.provider, draft.model) == (desk.provider, desk.model)
            )
        if rule == "stream yields plain text":
            pieces = list(desk.stream(TEXT))
            return all(type(piece) is str for piece in pieces) and bool("".join(pieces))
    except Exception:
        return False
    kinds: dict[str, Kind] = {
        "a busy service is unavailable": "unavailable",
        "a wrong key is rejected": "rejected",
        "a refusal is refused": "refused",
        "a cut-off reply is a bad reply": "bad_reply",
        "an empty reply is a bad reply": "bad_reply",
    }
    if rule in kinds:
        return raises_kind(lambda: desk.draft(TEXT), kinds[rule])
    if rule == "a reply that is not a triage is a bad reply":
        return raises_kind(lambda: desk.triage(TEXT), "bad_reply")
    return raises_kind(lambda: list(desk.stream(TEXT)), None)


def contract_failures(make: Make) -> list[str]:
    """Step 7.2's contract, unchanged: every rule of RULES the desk breaks. Given."""
    return [rule for rule in RULES if not kept(rule, make)]


if __name__ == "__main__":
    client, _ = recorded_ollama("triaged", "drafted")
    desk = OllamaDesk(client)
    print(desk.triage("The car park barrier is stuck."), desk.draft("When is breakfast?"))
    print("Ollama breaks", contract_failures(ollama_scenario))
    local, hosted = compare()
    print(f"On the recorded set of {local.total} messages: local {local}, hosted {hosted}")
