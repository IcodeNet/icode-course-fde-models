"""Step 6.4: prompt caching for the hotel's long instructions and information pack, which every call sends again.

Everything here is synthetic: acme-hotels is an invented hotel group, no message comes from a real guest, and the
prices are invented, in credits. No call leaves this computer: the recorded clients play both providers with the
replies saved in recorded.json, through httpx2's MockTransport, so they need no network, no API key and no money. Run
it with `python main.py`.
"""

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import openai

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
MAX_TOKENS = 300
# One key for every front-desk call, whoever the guest: OpenAI uses it to send requests that start the same way to
# the same cache. A key per guest would split the hotel's one shared prefix into many.
CACHE_KEY = "acme-riverside-front-desk"
RECORDED = Path(__file__).with_name("recorded.json")
PER = Decimal(1_000_000)


@dataclass(frozen=True)
class Pack:
    """What every call sends before the guest's words: the hotel's instructions and its information pack. Given."""

    instructions: str
    information: str


@dataclass(frozen=True)
class Price:
    """Step 6.2's price per million tokens, for the kinds of input caching changes. Invented. Given."""

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal


@dataclass(frozen=True)
class CacheUse:
    """One reply's input, each kind once: read fresh, written to the cache, read from the cache."""

    fresh: int
    written: int
    read: int

    @property
    def share_read(self) -> float:
        """The part of the input read from the cache, from 0 to 1."""
        total = self.fresh + self.written + self.read
        return self.read / total if total else 0.0


PACK = Pack(
    instructions="You draft replies for the front desk of the Acme Riverside Hotel. Answer only from the pack.",
    information="Breakfast is 7:00 to 10:30 on weekdays and 7:30 to 11:00 at weekends, in the river room. "
    "Check-out is at 11:00. The pool opens at 6:30. (In the hotel's service the pack is many pages long.)",
)


def recorded(*names: str) -> tuple[httpx2.Client, list[httpx2.Request]]:
    """An httpx2 client answered by the named replies in turn, and the requests it received. Given."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[names[min(len(sent), len(names)) - 1]]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    return httpx2.Client(transport=httpx2.MockTransport(answer)), sent


def recorded_anthropic(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client played by the named replies. Given."""
    http_client, sent = recorded(*names)
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def recorded_openai(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client played by the named replies. Given."""
    http_client, sent = recorded(*names)
    return openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def anthropic_request(pack: Pack, text: str) -> dict[str, Any]:
    """The keyword arguments of `messages.create` for one guest message, with the pack cached.

    `system` is two text blocks, the instructions and then the information, and only the information block carries
    `"cache_control": {"type": "ephemeral"}`: the cache holds the request up to and including the marked block, so
    the marker goes on the last part that is the same in every call. The guest's `text` is the one user message,
    after it, with no marker. Also `model` (ANTHROPIC_MODEL) and `max_tokens` (MAX_TOKENS); no top-level
    `cache_control`, which would mark the last block of the request, the guest's message.
    """
    return {
        "model": ANTHROPIC_MODEL,
        "max_tokens": MAX_TOKENS,
        "system": [
            {"type": "text", "text": pack.instructions},
            {"type": "text", "text": pack.information, "cache_control": {"type": "ephemeral"}},
        ],
        "messages": [{"role": "user", "content": text}],
    }


def openai_request(pack: Pack, text: str) -> dict[str, Any]:
    """The keyword arguments of `responses.create` for one guest message, shaped for OpenAI's automatic caching.

    `input` is two messages: first a "developer" message with the pack (the instructions, a blank line, then the
    information), which never changes, and then a "user" message with the guest's `text`. The pack goes in `input`,
    first, so every request begins the same way (the course does not rely on the top-level `instructions` field).
    `prompt_cache_key` is CACHE_KEY for every guest. Also `model` (OPENAI_MODEL), `max_output_tokens` (MAX_TOKENS)
    and `store=False` (step 1.2).
    """
    return {
        "model": OPENAI_MODEL,
        "input": [
            {"role": "developer", "content": f"{pack.instructions}\n\n{pack.information}"},
            {"role": "user", "content": text},
        ],
        "prompt_cache_key": CACHE_KEY,
        "max_output_tokens": MAX_TOKENS,
        "store": False,
    }


def cache_use(reply: anthropic.types.Message | openai.types.responses.Response) -> CacheUse:
    """How a reply's input met the cache, read as step 6.2 reads usage.

    A Message: fresh `input_tokens`, written `cache_creation_input_tokens`, read `cache_read_input_tokens` (None is
    0). A Response: read `input_tokens_details.cached_tokens`, written `cache_write_tokens`, and fresh what is left of
    `input_tokens`.
    """
    if isinstance(reply, openai.types.responses.Response):
        if reply.usage is None:
            return CacheUse(0, 0, 0)
        details = reply.usage.input_tokens_details
        written, read = details.cache_write_tokens, details.cached_tokens
        return CacheUse(reply.usage.input_tokens - written - read, written, read)
    usage = reply.usage
    return CacheUse(usage.input_tokens, usage.cache_creation_input_tokens or 0, usage.cache_read_input_tokens or 0)


def saving(use: CacheUse, price: Price) -> Decimal:
    """What caching saved on one reply's input, against sending all of it fresh: the whole input at the input price,
    minus what it cost (fresh at the input price, written at the cache-write price, read at the cache-read price),
    per million tokens. Negative when writing the cache cost more than it saved this time."""
    whole = (use.fresh + use.written + use.read) * price.input
    paid = use.fresh * price.input + use.written * price.cache_write + use.read * price.cache_read
    return (whole - paid) / PER


if __name__ == "__main__":
    price = Price(input=Decimal(2), cache_write=Decimal("2.5"), cache_read=Decimal("0.2"))
    client, _ = recorded_anthropic("first_call", "second_call")
    for text in ("When is breakfast on Sunday?", "Is the pool open early?"):
        use = cache_use(client.messages.create(**anthropic_request(PACK, text)))
        print(f"{text} {use}, {use.share_read:.0%} read from the cache, saving {saving(use, price)} credits")
