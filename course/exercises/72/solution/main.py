"""Step 7.2: contract tests, one set of promises that every adapter must keep, run against each adapter.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play both providers with the replies saved in recorded.json, through
httpx2's MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import anthropic
import httpx2
import openai
from pydantic import BaseModel, ConfigDict, ValidationError

MAX_TOKENS = 300
SYSTEM = "You sort guest messages and draft replies for the front desk of the Acme Riverside Hotel."
RECORDED = Path(__file__).with_name("recorded.json")
Provider = Literal["anthropic", "openai"]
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
    """Step 7.1's adapter on the Messages API. Given."""

    provider = "anthropic"

    def __init__(self, client: anthropic.Anthropic, model: str) -> None:
        self.client, self.model = client, model

    def triage(self, text: str) -> Triage:
        """`messages.create` with Triage's schema as the `output_config` format (`anthropic.transform_schema`, the
        schema step 2.1's `messages.parse` sends), inside mapped_errors. Judge `stop_reason` first, with check_stop,
        because a refusal can arrive as text that is not a triage; then read the text blocks with
        `Triage.model_validate_json`, also inside mapped_errors. Return the Triage itself, never the message."""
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
        """`messages.create` for a reply (step 1.1), inside mapped_errors, judged like triage by its `stop_reason`.
        Return Draft(<the text blocks joined>, "anthropic", <the model>)."""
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
    """Step 7.1's adapter on the Responses API. Given."""

    provider = "openai"

    def __init__(self, client: openai.OpenAI, model: str) -> None:
        self.client, self.model = client, model

    def triage(self, text: str) -> Triage:
        """`responses.parse` with Triage as the `text_format` (step 2.2), with `store=False`, inside mapped_errors,
        judged by check_response; then DeskError("bad_reply", ...) when there is no `output_parsed`. Return the
        Triage."""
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
        """`responses.create` for a reply (step 1.2), with `store=False`, inside mapped_errors, judged by
        check_response. Return Draft(<output_text>, "openai", <the model>)."""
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


Make = Callable[[str], DeskModel]
TEXT = "The car park barrier is stuck and I cannot get out."
SORTED = Triage(intent="parking", urgent=True, room_number=None)
# The scenarios every adapter is played in, and each provider's recording of it.
SCENARIOS = {
    "triaged": ("triaged", "openai_triaged"),
    "drafted": ("drafted", "openai_drafted"),
    "streamed": ("anthropic_streamed", "openai_streamed"),
    "overloaded": ("overloaded", "openai_overloaded"),
    "unauthorized": ("unauthorized", "openai_unauthorized"),
    "refused": ("refused", "openai_refused"),
    "cut_off": ("cut_off", "openai_incomplete"),
    "not_a_triage": ("not_a_triage", "openai_not_a_triage"),
    "stream_fails": ("anthropic_overloaded_midway", "openai_failed_midway"),
    "empty": ("empty_draft", "openai_empty"),
}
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


def anthropic_scenario(name: str) -> DeskModel:
    """An AnthropicDesk played in one scenario. Given."""
    client, _ = recorded_anthropic(SCENARIOS[name][0])
    return AnthropicDesk(client, "claude-haiku-5-5")


def openai_scenario(name: str) -> DeskModel:
    """An OpenAIDesk played in one scenario. Given."""
    client, _ = recorded_openai(SCENARIOS[name][1])
    return OpenAIDesk(client, "gpt-6.2-sol")


def raises_kind(call: Callable[[], object], kind: Kind | None) -> bool:
    """Whether `call()` raises a DeskError of `kind` (of any kind when `kind` is None), and nothing else.

    A call that returns, or raises any other exception, does not keep the promise: the point of the contract is that
    nothing but DeskError ever leaves an adapter.
    """
    try:
        call()
    except DeskError as error:
        return kind is None or error.kind == kind
    except Exception:
        return False
    return False


def kept(rule: str, make: Make) -> bool:
    """Whether a desk keeps one rule of RULES, each played on a fresh desk `make(<the rule's scenario>)`:

    - "triage returns a Triage": `triage(TEXT)` is exactly a Triage (not a subclass, not an SDK object) equal to
      SORTED.
    - "draft returns a Draft of plain text": `draft(TEXT)` is exactly a Draft whose `text` is a non-empty `str` and
      whose `provider` and `model` are the desk's own.
    - "stream yields plain text": every piece of `stream(TEXT)` is exactly a `str`, and they join to non-empty text.
    - "a busy service is unavailable", "a wrong key is rejected", "a refusal is refused", "a cut-off reply is a
      bad reply" and "an empty reply is a bad reply": `draft(TEXT)` raises a DeskError of that kind (raises_kind).
    - "a reply that is not a triage is a bad reply": `triage(TEXT)` raises a DeskError of kind "bad_reply".
    - "a stream that fails raises our error": reading all of `stream(TEXT)` raises a DeskError of any kind.
    Any other exception from the desk, or from `make` while it builds the desk, breaks the rule; kept never raises.
    """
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
    """Every rule of RULES the desk breaks, in the order of RULES; [] when it keeps them all."""
    return [rule for rule in RULES if not kept(rule, make)]


if __name__ == "__main__":
    for name, make in (("anthropic", anthropic_scenario), ("openai", openai_scenario)):
        print(name, contract_failures(make) or "keeps every rule")
