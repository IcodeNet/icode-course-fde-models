"""Tests for step 6.4. Both providers are played by recorded replies (recorded.json), and the prices are invented:
no network, no key, no cost."""

import json
from decimal import Decimal

import pytest

from main import (
    ANTHROPIC_MODEL,
    CACHE_KEY,
    MAX_TOKENS,
    OPENAI_MODEL,
    PACK,
    CacheUse,
    Pack,
    Price,
    anthropic_request,
    cache_use,
    openai_request,
    recorded_anthropic,
    recorded_openai,
    saving,
)

PRICE = Price(input=Decimal(2), cache_write=Decimal("2.5"), cache_read=Decimal("0.2"))
TEXT = "When is breakfast on Sunday?"


def markers(value) -> list[str]:
    """Where `cache_control` appears in a request body, as paths such as system.1."""
    found: list[str] = []

    def walk(node, path: str) -> None:
        if isinstance(node, dict):
            if "cache_control" in node:
                found.append(path)
            for key, child in node.items():
                walk(child, f"{path}.{key}" if path else key)
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f"{path}.{index}")

    walk(value, "")
    return found


# The Anthropic request: one marker, on the last part that never changes.


def test_the_marker_is_on_the_information_pack_and_nowhere_else():
    request = anthropic_request(PACK, TEXT)
    assert markers(request) == ["system.1"]
    assert request["system"][1] == {"type": "text", "text": PACK.information, "cache_control": {"type": "ephemeral"}}
    assert request["system"][0] == {"type": "text", "text": PACK.instructions}


def test_the_guests_words_come_after_the_cached_part_with_no_marker():
    request = anthropic_request(PACK, TEXT)
    assert request["messages"] == [{"role": "user", "content": TEXT}]
    assert "cache_control" not in request  # a top-level marker would land on the guest's message


def test_the_cached_part_is_the_same_for_every_guest():
    one, other = anthropic_request(PACK, TEXT), anthropic_request(PACK, "Is the pool open early?")
    assert (one["system"], one["model"]) == (other["system"], other["model"])


def test_the_request_is_sent_as_built():
    client, sent = recorded_anthropic("first_call")
    client.messages.create(**anthropic_request(PACK, TEXT))
    body = json.loads(sent[0].content)
    assert (body["model"], body["max_tokens"], markers(body)) == (ANTHROPIC_MODEL, MAX_TOKENS, ["system.1"])


# The OpenAI request: the same prefix first, one key for every guest.


def test_the_openai_request_puts_the_pack_first_in_a_developer_message_and_the_guest_last():
    request = openai_request(PACK, TEXT)
    assert request["input"] == [
        {"role": "developer", "content": f"{PACK.instructions}\n\n{PACK.information}"},
        {"role": "user", "content": TEXT},
    ]
    assert "instructions" not in request  # recent models do not cache the top-level instructions field
    assert (request["model"], request["max_output_tokens"], request["store"]) == (OPENAI_MODEL, MAX_TOKENS, False)


def test_every_guest_shares_one_cache_key():
    keys = {openai_request(PACK, text)["prompt_cache_key"] for text in (TEXT, "Is the pool open early?")}
    assert keys == {CACHE_KEY}


def test_a_different_pack_is_a_different_prefix():
    other = Pack(PACK.instructions, "Breakfast is 8:00 to 10:00.")
    assert openai_request(other, TEXT)["input"][0] != openai_request(PACK, TEXT)["input"][0]


# Reading the cache counts.


def test_the_first_call_writes_the_cache_and_the_second_reads_it():
    client, _ = recorded_anthropic("first_call", "second_call")
    first = cache_use(client.messages.create(**anthropic_request(PACK, TEXT)))
    second = cache_use(client.messages.create(**anthropic_request(PACK, "Is the pool open early?")))
    assert (first, second) == (CacheUse(30, 2400, 0), CacheUse(28, 0, 2400))
    assert second.share_read == pytest.approx(2400 / 2428)


def test_missing_cache_counts_are_zero():
    client, _ = recorded_anthropic("nothing_cached")
    use = cache_use(client.messages.create(**anthropic_request(PACK, TEXT)))
    assert use == CacheUse(2430, 0, 0) and use.share_read == 0.0


def test_openai_cache_counts_are_taken_out_of_its_whole_input():
    client, _ = recorded_openai("openai_first", "openai_second")
    first = cache_use(client.responses.create(**openai_request(PACK, TEXT)))
    second = cache_use(client.responses.create(**openai_request(PACK, TEXT)))
    assert (first, second) == (CacheUse(30, 2400, 0), CacheUse(28, 0, 2400))


# What it saves, with invented prices.


def test_writing_the_cache_can_cost_more_once_and_reading_it_saves_after():
    # Written: 2400 * (2 - 2.5) = -1200 per million. Read: 2400 * (2 - 0.2) = 4320 per million.
    assert saving(CacheUse(30, 2400, 0), PRICE) == Decimal("-0.0012")
    assert saving(CacheUse(28, 0, 2400), PRICE) == Decimal("0.00432")
    assert saving(CacheUse(2430, 0, 0), PRICE) == 0
