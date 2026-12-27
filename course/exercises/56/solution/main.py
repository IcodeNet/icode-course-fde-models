"""Step 5.5: a fallback model or provider, chosen in settings, when the first one is overloaded.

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
from pydantic_settings import BaseSettings, SettingsConfigDict

MAX_TOKENS = 300
RECORDED = Path(__file__).with_name("recorded.json")
Provider = Literal["anthropic", "openai"]


class Settings(BaseSettings):
    """Which provider and model answer first, and which answer when the first cannot.

    Read from environment variables that start with ACME_DESK_, such as ACME_DESK_FALLBACK_PROVIDER=anthropic, so
    the hotel changes its fallback without changing code. No key is read here: each client is made with its own.
    """

    model_config = SettingsConfigDict(env_prefix="ACME_DESK_", extra="forbid")

    primary_provider: Provider = "anthropic"
    primary_model: str = "claude-sonnet-5-6"
    fallback_provider: Provider = "anthropic"
    fallback_model: str = "claude-haiku-5-5"


@dataclass(frozen=True)
class Answer:
    """A draft, and which provider and model wrote it, so the front desk and the log can say so."""

    text: str
    provider: Provider
    model: str


@dataclass(frozen=True)
class ForAPerson:
    """A message that a member of staff must read, and the reason why. The reason never repeats the guest's words."""

    reason: str


class DeadlineExceeded(Exception):
    """Step 5.4's error: too little time is left for another attempt, so none is left for a fallback either."""


Ask = Callable[[str, str], str]


def replaying(*names: str) -> tuple[httpx2.Client, list[httpx2.Request]]:
    """An httpx2 client answered by the named replies in turn. Given: nothing to write."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def replay(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = recorded[names[min(len(sent), len(names)) - 1]]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    return httpx2.Client(transport=httpx2.MockTransport(replay)), sent


def anthropic_asker(*names: str) -> tuple[Ask, list[httpx2.Request]]:
    """ask(model, text) for the Messages API, played by the named replies, no retries of the SDK's own. Given."""
    http_client, sent = replaying(*names)
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0)

    def ask(model: str, text: str) -> str:
        message = client.messages.create(
            model=model, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}]
        )
        return "".join(block.text for block in message.content if block.type == "text")

    return ask, sent


def openai_asker(*names: str) -> tuple[Ask, list[httpx2.Request]]:
    """ask(model, text) for the Responses API, played by the named replies, no retries of the SDK's own. Given."""
    http_client, sent = replaying(*names)
    client = openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0)

    def ask(model: str, text: str) -> str:
        return client.responses.create(model=model, input=text, max_output_tokens=MAX_TOKENS, store=False).output_text

    return ask, sent


def falls_back(error: BaseException) -> bool:
    """Whether the other model or provider is worth asking after this error: only when the first one is overloaded
    (`anthropic.OverloadedError`, status 529).

    Every other error fails the same way with any model, or leaves no time for one: a bad request, a wrong key, a
    request too large, or DeadlineExceeded, which means the whole answer's time is used up. A plain server error (500)
    is step 5.2's to retry, not a sign that the service is busy. And in this course a 429 counts as a limit on the
    hotel's own account, which step 5.3 paces, so it is not a reason to fall back either.
    """
    return isinstance(error, anthropic.OverloadedError)


def answer(settings: Settings, askers: dict[Provider, Ask], text: str) -> Answer | ForAPerson:
    """A draft from the primary provider and model, or from the fallback when falls_back says so.

    - The primary answers: Answer(text, primary_provider, primary_model).
    - The primary raises an error that falls_back accepts: ask the fallback; its answer is Answer(text,
      fallback_provider, fallback_model). If the fallback raises too, it is "neither model could answer
      (<error class name of the fallback's error>)".
    - The primary raises any other error: "the model could not answer (<error class name>)", and the fallback is
      never asked.
    `askers` maps each provider to its ask(model, text).
    """
    try:
        return Answer(
            askers[settings.primary_provider](settings.primary_model, text),
            settings.primary_provider,
            settings.primary_model,
        )
    except Exception as error:
        if not falls_back(error):
            return ForAPerson(f"the model could not answer ({type(error).__name__})")
    try:
        return Answer(
            askers[settings.fallback_provider](settings.fallback_model, text),
            settings.fallback_provider,
            settings.fallback_model,
        )
    except Exception as error:
        return ForAPerson(f"neither model could answer ({type(error).__name__})")


if __name__ == "__main__":
    first, _ = anthropic_asker("overloaded", "answered")
    other, _ = openai_asker("openai_answered")
    settings = Settings(fallback_provider="openai", fallback_model="gpt-6.2-sol")
    print(answer(settings, {"anthropic": first, "openai": other}, "Hello, what time is breakfast on Sunday?"))
