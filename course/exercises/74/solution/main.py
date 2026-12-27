"""Step 7.3: LiteLLM as one more adapter, behind the hotel's own interface, held to the same contract.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: every LiteLLM call here passes `mock_response`, which makes LiteLLM build the reply itself
instead of sending the request, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal, Protocol

# LiteLLM refreshes its price list from the internet when it is imported, unless told to keep to the copy it ships
# with: the tests run offline, so this comes before the import.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm  # noqa: E402
import openai  # noqa: E402
from pydantic import BaseModel, ConfigDict, ValidationError  # noqa: E402

# LiteLLM prints a help message on every error it raises; the adapter reports errors itself.
litellm.suppress_debug_info = True

MAX_TOKENS = 300
SYSTEM = "You sort guest messages and draft replies for the front desk of the Acme Riverside Hotel."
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


def model_id(provider: str, model: str) -> str:
    """The model as LiteLLM names it: the provider, a slash, then the provider's own model name, such as
    "anthropic/claude-haiku-5-5". The prefix is what tells LiteLLM which provider to call."""
    return f"{provider}/{model}"


@contextmanager
def litellm_errors(provider: str) -> Iterator[None]:
    """Turn LiteLLM's errors, and a reply that does not fit Triage, into DeskError. In this order:

    - `litellm.exceptions.ContentPolicyViolationError` (a kind of BadRequestError): "refused".
    - `litellm.exceptions.ContextWindowExceededError` (also a BadRequestError): "rejected".
    - A connection error or a timeout (`openai.APIConnectionError`, of which LiteLLM's are kinds): "unavailable".
    - Any other error with a status (`openai.APIStatusError`, of which LiteLLM's are kinds): kind_of_status.
    - Pydantic's ValidationError: "bad_reply".
    - Any other error of the OpenAI SDK's kind (`openai.APIError`, which LiteLLM's catch-all APIError and its reply
      validation errors are, with no status of their own sometimes): kind_of_status of its `status_code` when it has
      one, otherwise "unavailable".
    The detail is the error's class name; the original error stays as the cause.
    """
    try:
        yield
    except litellm.exceptions.ContentPolicyViolationError as error:
        raise DeskError("refused", provider, type(error).__name__) from error
    except litellm.exceptions.ContextWindowExceededError as error:
        raise DeskError("rejected", provider, type(error).__name__) from error
    except openai.APIConnectionError as error:
        raise DeskError("unavailable", provider, type(error).__name__) from error
    except openai.APIStatusError as error:
        raise DeskError(kind_of_status(error.status_code), provider, type(error).__name__) from error
    except ValidationError as error:
        raise DeskError("bad_reply", provider, type(error).__name__) from error
    except openai.APIError as error:
        status = getattr(error, "status_code", None)
        kind: Kind = kind_of_status(status) if isinstance(status, int) else "unavailable"
        raise DeskError(kind, provider, type(error).__name__) from error


def check_finish(provider: str, finish_reason: str | None) -> None:
    """LiteLLM speaks OpenAI's Chat Completions for every provider: "stop" is a whole reply, "content_filter" a
    refusal, and anything else ("length" among them) is not a whole reply. Given."""
    if finish_reason == "content_filter":
        raise DeskError("refused", provider, "content_filter")
    if finish_reason != "stop":
        raise DeskError("bad_reply", provider, f"finished: {finish_reason}")


class LiteLLMDesk:
    """The interface through LiteLLM: one adapter for any provider LiteLLM knows.

    `extra` is passed to every `litellm.completion` call; the tests pass `mock_response` through it.
    """

    def __init__(self, provider: str, model: str, **extra: Any) -> None:
        self.provider, self.model, self.extra = provider, model, extra

    def messages(self, text: str) -> list[dict[str, str]]:
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]

    def triage(self, text: str) -> Triage:
        """`litellm.completion` with model_id, the messages, MAX_TOKENS as `max_tokens` and Triage as the
        `response_format`, inside litellm_errors. Judge the first choice's `finish_reason` with check_finish, then read
        its message's `content` with `Triage.model_validate_json`, also inside litellm_errors."""
        with litellm_errors(self.provider):
            response = litellm.completion(
                model=model_id(self.provider, self.model),
                messages=self.messages(text),
                max_tokens=MAX_TOKENS,
                response_format=Triage,
                **self.extra,
            )
            choice = response.choices[0]
            check_finish(self.provider, choice.finish_reason)
            return Triage.model_validate_json(choice.message.content or "")

    def draft(self, text: str) -> Draft:
        """`litellm.completion` with model_id, the messages and MAX_TOKENS, inside litellm_errors, judged by
        check_finish. Return Draft(<the first choice's content>, <the provider>, <the model>), or DeskError("bad_reply",
        ...) when that content is empty or only spaces."""
        with litellm_errors(self.provider):
            response = litellm.completion(
                model=model_id(self.provider, self.model),
                messages=self.messages(text),
                max_tokens=MAX_TOKENS,
                **self.extra,
            )
        choice = response.choices[0]
        check_finish(self.provider, choice.finish_reason)
        text = choice.message.content or ""
        if not text.strip():
            raise DeskError("bad_reply", self.provider, "the reply holds no draft")
        return Draft(text, self.provider, self.model)

    def stream(self, text: str) -> Iterator[str]:
        """The reply's text as it arrives, from `litellm.completion(..., stream=True)`, then check_finish. Given."""
        finish = None
        with litellm_errors(self.provider):
            chunks = litellm.completion(
                model=model_id(self.provider, self.model),
                messages=self.messages(text),
                max_tokens=MAX_TOKENS,
                stream=True,
                **self.extra,
            )
            for chunk in chunks:
                if not chunk.choices:  # a chunk can carry only usage, with no choice
                    continue
                choice = chunk.choices[0]
                if choice.delta.content:
                    yield choice.delta.content
                finish = choice.finish_reason or finish
        check_finish(self.provider, finish)


TRIAGE_JSON = '{"intent": "parking", "urgent": true, "room_number": null}'
REPLY = "Hello, I am sorry about the barrier: a member of staff is on the way to open it."


def finished(content: str | None, finish_reason: str) -> dict[str, Any]:
    """A whole mocked reply whose first choice ends with `finish_reason`. Given."""
    return {
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": {"role": "assistant", "content": content}}]
    }


def mock_error(cls: type[Exception]) -> Exception:
    """One of LiteLLM's own errors, as LiteLLM raises it for an Anthropic model. Given."""
    return cls(message="Recorded error.", llm_provider="anthropic", model="claude-haiku-5-5")  # type: ignore[call-arg]


# What LiteLLM's mock_response plays in each of step 7.2's scenarios: a text, a whole reply, or an error to raise.
SCENARIOS: dict[str, Any] = {
    "triaged": TRIAGE_JSON,
    "drafted": REPLY,
    "streamed": REPLY,
    "overloaded": mock_error(litellm.exceptions.ServiceUnavailableError),
    "unauthorized": mock_error(litellm.exceptions.AuthenticationError),
    "refused": finished(None, "content_filter"),
    "cut_off": finished("Hello, I am sorry about", "length"),
    "not_a_triage": '{"intent": "car park", "urgent": "yes"}',
    "stream_fails": "Exception: mock_streaming_error",
    "empty": finished("", "stop"),
}


def litellm_scenario(name: str) -> DeskModel:
    """A LiteLLMDesk for Anthropic's model, played in one of step 7.2's scenarios. Given."""
    return LiteLLMDesk("anthropic", "claude-haiku-5-5", mock_response=SCENARIOS[name])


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
    print(
        model_id("anthropic", "claude-haiku-5-5"),
        LiteLLMDesk("anthropic", "claude-haiku-5-5", mock_response=REPLY).draft("Hi"),
    )
    print(
        "LiteLLM keeps",
        "every rule" if not contract_failures(litellm_scenario) else contract_failures(litellm_scenario),
    )
