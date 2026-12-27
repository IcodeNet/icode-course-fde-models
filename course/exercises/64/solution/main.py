"""Step 6.3: budgets per call, per guest and per day, checked before a call, with max_tokens from what is left.

Everything here is synthetic: acme-hotels is an invented hotel group, no message comes from a real guest, and the
prices and budgets are invented, in an invented currency called credits. No call leaves this computer: the recorded
client plays the model with the replies saved in recorded.json, through httpx2's MockTransport, so it needs no network,
no API key and no money. Run it with `python main.py`.
"""

import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Literal

import anthropic
import httpx2
from pydantic import BaseModel, ConfigDict

RECORDED = Path(__file__).with_name("recorded.json")
PRICES = Path(__file__).with_name("prices.json")
PER = Decimal(1_000_000)
# The better model first, and the cheaper one when the budget left cannot pay for a useful reply from it.
PRIMARY = "claude-sonnet-5-6"
CHEAPER = "claude-haiku-5-5"
# The longest reply the front desk asks for (step 1.1), and the shortest one worth writing: a reply cut below it
# would end before it says anything useful, so a budget that cannot pay for it is spent.
MAX_TOKENS = 300
LEAST_TOKENS = 100
Limit = Literal["call", "guest", "day"]
REASONS: dict[Limit, str] = {
    "call": "one call's budget cannot pay for a useful reply",
    "guest": "this guest's budget for today is spent",
    "day": "the hotel's budget for today is spent",
}


class Price(BaseModel):
    """What one model charges per million tokens (step 6.2). Given."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal


class Prices(BaseModel):
    """The price list of step 6.2, for "anthropic/<model>". Given."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: str
    per_million_tokens: dict[str, Price]

    def of(self, model: str) -> Price:
        return self.per_million_tokens[f"anthropic/{model}"]


class Budgets(BaseModel):
    """The most one call, one guest in a day, and the whole hotel in a day may spend. Settings, in credits. Given."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    per_call: Decimal = Decimal("0.012")
    per_guest_per_day: Decimal = Decimal("0.03")
    per_day: Decimal = Decimal("1")


@dataclass(frozen=True)
class Spend:
    """What one call cost, for whom and on which day: a ledger entry (step 6.2), cut down to what budgets need."""

    guest: str
    day: date
    cost: Decimal


@dataclass(frozen=True)
class Call:
    """A call the budget can pay for: the model, and the max_tokens it may ask for."""

    model: str
    max_tokens: int


@dataclass(frozen=True)
class CutShort:
    """A reply that stopped at its max_tokens (`stop_reason` "max_tokens"): paid for, but not a whole answer, so it
    goes to a person with what it says so far."""

    text: str


@dataclass(frozen=True)
class NoDraft:
    """A reply that is not a draft at all, such as a refusal or a request for a tool (`stop_reason` other than
    "end_turn" and "max_tokens"): paid for, and handed to a person with the reason."""

    reason: str


@dataclass(frozen=True)
class Refused:
    """No call: the reason names the budget that stopped it. The message goes to a person."""

    reason: str


def load_prices(path: Path = PRICES) -> Prices:
    """The invented price list. Given: nothing to write."""
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("_about", None)
    return Prices.model_validate(data)


def recorded_client(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client played by the named replies, with no retries of the SDK's own. Given."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[names[min(len(sent), len(names)) - 1]]
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    http_client = httpx2.Client(transport=httpx2.MockTransport(answer))
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def spend_of(message: anthropic.types.Message, price: Price) -> Decimal:
    """What a reply cost, as step 6.2 prices it. Given: nothing to write."""
    usage = message.usage
    return (
        usage.input_tokens * price.input
        + (usage.cache_creation_input_tokens or 0) * price.cache_write
        + (usage.cache_read_input_tokens or 0) * price.cache_read
        + usage.output_tokens * price.output
    ) / PER


def left_for(spent: list[Spend], guest: str, day: date, budgets: Budgets) -> tuple[Decimal, Limit]:
    """How much the next call may spend, and which limit that is: the least of one call's budget, what is left of
    this guest's budget for `day`, and what is left of the hotel's budget for `day`.

    Only spending on `day` counts; for the guest, only theirs. On a tie the first in the order call, guest, day is
    named. What is left is never below 0.
    """
    today = sum((item.cost for item in spent if item.day == day), Decimal(0))
    theirs = sum((item.cost for item in spent if item.day == day and item.guest == guest), Decimal(0))
    limits: list[tuple[Decimal, Limit]] = [
        (budgets.per_call, "call"),
        (budgets.per_guest_per_day - theirs, "guest"),
        (budgets.per_day - today, "day"),
    ]
    amount, limit = min(limits, key=lambda item: item[0])  # min keeps the first of equal amounts
    return max(amount, Decimal(0)), limit


def affordable_tokens(left: Decimal, input_tokens: int, price: Price) -> int:
    """How many output tokens `left` can pay for, once the input is paid: the input at the higher of the fresh input
    price and the cache-write price (input written to the cache can cost more than input read fresh, step 6.4), then
    whole output tokens, rounded down. Never below 0."""
    after_input = left - input_tokens * max(price.input, price.cache_write) / PER
    if after_input <= 0:
        return 0
    return int((after_input / (price.output / PER)).to_integral_value(rounding=ROUND_FLOOR))


def plan_call(
    spent: list[Spend], guest: str, day: date, input_tokens: int, budgets: Budgets, prices: Prices
) -> Call | Refused:
    """The call the budgets allow, decided before it is made.

    Try PRIMARY, then CHEAPER. For each, the max_tokens is the smaller of MAX_TOKENS and affordable_tokens with the
    budget left (left_for); the first model that can pay for at least LEAST_TOKENS gets Call(model, max_tokens), so a
    tight budget first shortens the reply, then switches to the cheaper model. When neither can, Refused with the
    reason in REASONS for the limit that left_for named.
    """
    left, limit = left_for(spent, guest, day, budgets)
    for model in (PRIMARY, CHEAPER):
        tokens = min(MAX_TOKENS, affordable_tokens(left, input_tokens, prices.of(model)))
        if tokens >= LEAST_TOKENS:
            return Call(model, tokens)
    return Refused(REASONS[limit])


def draft_within(
    client: anthropic.Anthropic,
    spent: list[Spend],
    guest: str,
    day: date,
    text: str,
    input_tokens: int,
    budgets: Budgets,
    prices: Prices,
) -> str | CutShort | NoDraft | Refused:
    """A draft only when the budgets allow it, and its cost added to `spent` afterwards.

    Plan first with plan_call (`input_tokens` is step 6.1's count of the request). A Refused is returned as it is,
    and no request is sent. Otherwise send `messages.create` with the plan's model and max_tokens and one user message
    with `text`, and append Spend(guest, day, spend_of(<reply>, <the price of the model the reply names>)) to
    `spent`, as step 6.2 prices a reply by `reply.model`. Then, by the reply's `stop_reason`: "end_turn" returns the
    text; "max_tokens" returns CutShort(<the text>), because a shorter max_tokens can cut a reply off; anything else
    returns NoDraft("the reply is not a draft: <stop_reason>"), as step 1.1 never passes a refusal or a tool request
    off as a reply. Every reply is paid for all the same.
    """
    plan = plan_call(spent, guest, day, input_tokens, budgets, prices)
    if isinstance(plan, Refused):
        return plan
    message = client.messages.create(
        model=plan.model, max_tokens=plan.max_tokens, messages=[{"role": "user", "content": text}]
    )
    spent.append(Spend(guest, day, spend_of(message, prices.of(message.model))))
    text = "".join(block.text for block in message.content if block.type == "text")
    if message.stop_reason == "end_turn":
        return text
    if message.stop_reason == "max_tokens":
        return CutShort(text)
    return NoDraft(f"the reply is not a draft: {message.stop_reason}")


if __name__ == "__main__":
    prices, budgets, today = load_prices(), Budgets(), date(2027, 1, 15)
    spent = [Spend("guest-0007", today, Decimal("0.025"))]
    for guest in ("guest-0001", "guest-0007"):
        print(guest, plan_call(spent, guest, today, 100, budgets, prices))
    client, _ = recorded_client("answered_by_sonnet")
    print(draft_within(client, spent, "guest-0001", today, "Hello, when is breakfast?", 100, budgets, prices))
    print(f"Spent today: {sum(item.cost for item in spent)} {prices.currency}")
