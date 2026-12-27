"""Step 6.2: a cost ledger, from the `usage` of every reply, priced from a settings file.

Everything here is synthetic: acme-hotels is an invented hotel group, no message comes from a real guest, and the
prices in prices.json are invented, not any provider's. No call leaves this computer: the recorded clients play both
providers with the replies saved in recorded.json, through httpx2's MockTransport, so they need no network, no API
key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Literal

import anthropic
import httpx2
import openai
from pydantic import BaseModel, ConfigDict

RECORDED = Path(__file__).with_name("recorded.json")
PRICES = Path(__file__).with_name("prices.json")
# Prices are per million tokens, as providers state them.
PER = Decimal(1_000_000)
Provider = Literal["anthropic", "openai"]
Reply = anthropic.types.Message | openai.types.responses.Response


class Price(BaseModel):
    """What one model charges per million tokens: input read fresh, input written to the cache, input read from the
    cache, and output. Given."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal


class Prices(BaseModel):
    """The price list: a currency and a Price for each "provider/model". Read from a file, never written in code."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: str
    per_million_tokens: dict[str, Price]


def load_prices(path: Path = PRICES) -> Prices:
    """The price list in a JSON file, checked by Pydantic. Given: nothing to write."""
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("_about", None)
    return Prices.model_validate(data)


@dataclass(frozen=True)
class Tokens:
    """One reply's tokens, each kind once: input read fresh, written to the cache, read from the cache, and output."""

    fresh: int
    cache_write: int
    cache_read: int
    output: int


@dataclass(frozen=True)
class Entry:
    """One line of the ledger: who answered, the request id, the tokens and what they cost."""

    provider: Provider
    model: str
    request_id: str | None
    tokens: Tokens
    cost: Decimal


class UnknownPrice(Exception):
    """A reply from a model the price list does not name: never charged as zero."""


def recorded_reply(name: str) -> Reply:
    """One recorded reply, through the SDK it belongs to, so it carries its request id. Given: nothing to write."""
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])
    )
    http_client = httpx2.Client(transport=transport)
    if reply["body"].get("object") == "response":
        client = openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0)
        return client.responses.create(model=reply["body"]["model"], input="Hello", store=False)
    claude = anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0)
    return claude.messages.create(
        model=reply["body"]["model"], max_tokens=300, messages=[{"role": "user", "content": "Hello"}]
    )


def anthropic_tokens(usage: anthropic.types.Usage) -> Tokens:
    """A Messages API reply's tokens. Its three input counts do not overlap (step 1.1): `input_tokens` is read fresh,
    `cache_creation_input_tokens` is written to the cache and `cache_read_input_tokens` is read from it; either cache
    count can be None, which is 0."""
    return Tokens(
        fresh=usage.input_tokens,
        cache_write=usage.cache_creation_input_tokens or 0,
        cache_read=usage.cache_read_input_tokens or 0,
        output=usage.output_tokens,
    )


def openai_tokens(usage: openai.types.responses.ResponseUsage) -> Tokens:
    """A Responses API reply's tokens. Here `input_tokens` is the whole input, and `input_tokens_details` breaks it
    down: `cached_tokens` were read from the cache and `cache_write_tokens` written to it, so the fresh input is what
    is left once both are taken away."""
    details = usage.input_tokens_details
    return Tokens(
        fresh=usage.input_tokens - details.cached_tokens - details.cache_write_tokens,
        cache_write=details.cache_write_tokens,
        cache_read=details.cached_tokens,
        output=usage.output_tokens,
    )


def cost(tokens: Tokens, price: Price) -> Decimal:
    """What the tokens cost: each kind times its own price, per million tokens (PER), exactly, as a Decimal."""
    return (
        tokens.fresh * price.input
        + tokens.cache_write * price.cache_write
        + tokens.cache_read * price.cache_read
        + tokens.output * price.output
    ) / PER


@dataclass
class Ledger:
    """Every reply's tokens and cost, priced from `prices`. Given, apart from `record`."""

    prices: Prices
    entries: list[Entry] = field(default_factory=list)

    def record(self, reply: Reply) -> Entry:
        """Add one reply to the ledger and return its entry.

        The provider is "openai" for a Response and "anthropic" for a Message; the model is the one the reply names
        (`reply.model`), and the price is `prices.per_million_tokens["<provider>/<model>"]`. A model with no price
        raises UnknownPrice("no price for <provider>/<model>"), and nothing is added. The request id is the reply's
        `_request_id`.
        """
        if isinstance(reply, openai.types.responses.Response):
            provider: Provider = "openai"
            if reply.usage is None:
                raise ValueError(f"no usage in {reply.id}")
            tokens = openai_tokens(reply.usage)
        else:
            provider = "anthropic"
            tokens = anthropic_tokens(reply.usage)
        key = f"{provider}/{reply.model}"
        if key not in self.prices.per_million_tokens:
            raise UnknownPrice(f"no price for {key}")
        entry = Entry(
            provider, reply.model, reply._request_id, tokens, cost(tokens, self.prices.per_million_tokens[key])
        )
        self.entries.append(entry)
        return entry

    def total(self) -> Decimal:
        return sum((entry.cost for entry in self.entries), Decimal(0))

    def by_model(self) -> dict[str, Decimal]:
        totals: dict[str, Decimal] = {}
        for entry in self.entries:
            key = f"{entry.provider}/{entry.model}"
            totals[key] = totals.get(key, Decimal(0)) + entry.cost
        return totals


if __name__ == "__main__":
    ledger = Ledger(load_prices())
    for name in ("answered", "cache_written", "cache_read", "openai_cached"):
        entry = ledger.record(recorded_reply(name))
        print(f"{entry.request_id}: {entry.tokens} costs {entry.cost} {ledger.prices.currency}")
    print(f"Total: {ledger.total()} {ledger.prices.currency}; by model: {ledger.by_model()}")
