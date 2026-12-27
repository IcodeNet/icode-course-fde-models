"""Tests for step 6.2. Both providers are played by recorded replies (recorded.json), and the prices are invented
(prices.json): no network, no key, no cost."""

from decimal import Decimal

import pytest

from main import (
    Ledger,
    Price,
    Prices,
    Tokens,
    UnknownPrice,
    anthropic_tokens,
    cost,
    load_prices,
    openai_tokens,
    recorded_reply,
)

# Easy numbers to check by hand: 1, 2, 3 and 4 credits per million tokens of each kind.
SIMPLE = Price(input=Decimal(1), cache_write=Decimal(2), cache_read=Decimal(3), output=Decimal(4))


def usage(name: str):
    return recorded_reply(name).usage


# Tokens: each kind once.


@pytest.mark.parametrize(
    ("name", "tokens"),
    [
        ("answered", Tokens(96, 0, 0, 14)),
        ("cache_written", Tokens(12, 1800, 0, 20)),
        ("cache_read", Tokens(12, 0, 1800, 20)),
        ("no_cache_counts", Tokens(96, 0, 0, 14)),
    ],
)
def test_anthropic_input_counts_are_three_kinds_that_do_not_overlap(name, tokens):
    assert anthropic_tokens(usage(name)) == tokens


@pytest.mark.parametrize(
    ("name", "tokens"), [("openai_cached", Tokens(200, 0, 1800, 20)), ("openai_written", Tokens(200, 1800, 0, 20))]
)
def test_openai_cached_and_written_tokens_are_taken_out_of_the_input(name, tokens):
    assert openai_tokens(usage(name)) == tokens


# cost: each kind at its own price, exactly.


def test_each_kind_of_token_is_charged_at_its_own_price():
    # 1 * 1 + 10 * 2 + 100 * 3 + 1000 * 4 = 4321 credits per million tokens.
    assert cost(Tokens(1, 10, 100, 1000), SIMPLE) == Decimal("0.004321")


def test_cached_tokens_are_charged_at_the_cache_price_not_the_full_one():
    read = cost(Tokens(0, 0, 1_000_000, 0), SIMPLE)
    assert read == Decimal(3) and read != SIMPLE.input


def test_money_is_exact():
    assert cost(Tokens(1, 0, 0, 0), SIMPLE) * 1_000_000 == 1
    assert isinstance(cost(Tokens(1, 0, 0, 0), SIMPLE), Decimal)


# The ledger.


def test_the_ledger_prices_each_reply_from_the_price_list_and_keeps_its_request_id():
    ledger = Ledger(load_prices())
    entry = ledger.record(recorded_reply("answered"))
    assert (entry.provider, entry.model, entry.request_id) == ("anthropic", "claude-haiku-5-5", "req_acme_recorded_01")
    assert entry.cost == Decimal("0.000332")  # 96 * 2 + 14 * 10 credits per million
    ledger.record(recorded_reply("openai_cached"))
    assert ledger.entries[1].provider == "openai" and ledger.entries[1].cost == Decimal("0.00184")
    assert ledger.total() == Decimal("0.002172")


def test_a_cache_read_costs_less_than_writing_it():
    ledger = Ledger(load_prices())
    written = ledger.record(recorded_reply("cache_written")).cost
    read = ledger.record(recorded_reply("cache_read")).cost
    assert (written, read) == (Decimal("0.004724"), Decimal("0.000584"))


def test_the_prices_come_from_the_list_passed_in_not_from_code():
    simple = Prices(currency="credits", per_million_tokens={"anthropic/claude-haiku-5-5": SIMPLE})
    assert Ledger(simple).record(recorded_reply("answered")).cost == Decimal("0.000152")  # 96 * 1 + 14 * 4


def test_each_model_has_its_own_price():
    ledger = Ledger(load_prices())
    ledger.record(recorded_reply("answered"))
    ledger.record(recorded_reply("sonnet"))
    assert ledger.by_model() == {
        "anthropic/claude-haiku-5-5": Decimal("0.000332"),
        "anthropic/claude-sonnet-5-6": Decimal("0.000996"),
    }


def test_a_model_with_no_price_is_never_charged_as_zero():
    ledger = Ledger(load_prices())
    with pytest.raises(UnknownPrice, match="no price for anthropic/claude-unlisted-1"):
        ledger.record(recorded_reply("unpriced"))
    assert ledger.entries == []
