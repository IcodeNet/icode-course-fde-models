"""Tests for step 6.1. Both providers are played by recorded replies (recorded.json): no network, no key, no cost."""

import json

import pytest

from main import (
    ANTHROPIC_MODEL,
    INPUT_CAP,
    MAX_TOKENS,
    OPENAI_MODEL,
    Size,
    checked_draft,
    count_anthropic,
    count_openai,
    recorded_anthropic,
    recorded_openai,
    size_check,
)

SYSTEM = "You draft replies for the front desk of the Acme Riverside Hotel."
TEXT = "Hello, what time is breakfast on Sunday?"


def paths(sent) -> list[str]:
    return [request.url.path for request in sent]


# Counting, by each provider's own endpoint.


def test_anthropic_counts_the_same_request_it_would_be_sent():
    client, sent = recorded_anthropic("counted_small")
    assert count_anthropic(client, SYSTEM, TEXT) == 41
    assert paths(sent) == ["/v1/messages/count_tokens"]
    body = json.loads(sent[0].content)
    assert body == {"model": ANTHROPIC_MODEL, "system": SYSTEM, "messages": [{"role": "user", "content": TEXT}]}


def test_openai_counts_the_same_request_it_would_be_sent():
    client, sent = recorded_openai("openai_counted")
    assert count_openai(client, SYSTEM, TEXT) == 38
    assert paths(sent) == ["/v1/responses/input_tokens"]
    assert json.loads(sent[0].content) == {"model": OPENAI_MODEL, "instructions": SYSTEM, "input": TEXT}


def test_a_count_is_the_providers_not_a_guess_from_the_characters():
    # 105 characters, which a rule of four characters a token would call 26: the provider says 41.
    client, _ = recorded_anthropic("counted_small")
    assert count_anthropic(client, SYSTEM, TEXT) != (len(SYSTEM) + len(TEXT)) // 4


# size_check on its own.


@pytest.mark.parametrize(
    ("tokens", "window", "size"),
    [
        (41, 200_000, Size(41, INPUT_CAP, None)),
        (INPUT_CAP, 200_000, Size(INPUT_CAP, INPUT_CAP, None)),
        (INPUT_CAP + 1, 200_000, Size(INPUT_CAP + 1, INPUT_CAP, "over the hotel's cap (8001 of 8000 tokens)")),
        (5200, 4000, Size(5200, 4000, "too big for the model's window (5200 of 4000 tokens)")),
        (9150, 4000, Size(9150, 4000, "too big for the model's window (9150 of 4000 tokens)")),
        (3999, 4000, Size(3999, 4000, None)),
        (41, None, Size(41, INPUT_CAP, None)),
        (9150, None, Size(9150, INPUT_CAP, "over the hotel's cap (9150 of 8000 tokens)")),
    ],
)
def test_the_limit_is_the_smaller_of_the_cap_and_the_window(tokens, window, size):
    assert size_check(tokens, window) == size


def test_the_cap_is_a_setting():
    assert size_check(500, 200_000, cap=400).reason == "over the hotel's cap (500 of 400 tokens)"


# checked_draft: count first, send only what fits.


def test_a_request_that_fits_is_counted_then_sent():
    client, sent = recorded_anthropic("counted_small", "model_info", "answered")
    assert checked_draft(client, SYSTEM, TEXT) == "Hello, breakfast on Sunday starts at 7:30."
    assert paths(sent) == ["/v1/messages/count_tokens", f"/v1/models/{ANTHROPIC_MODEL}", "/v1/messages"]
    body = json.loads(sent[2].content)
    assert (body["model"], body["max_tokens"], body["system"]) == (ANTHROPIC_MODEL, MAX_TOKENS, SYSTEM)


def test_a_request_over_the_cap_is_never_sent():
    client, sent = recorded_anthropic("counted_huge", "model_info", "answered")
    result = checked_draft(client, SYSTEM, TEXT)
    assert result == Size(9150, INPUT_CAP, "over the hotel's cap (9150 of 8000 tokens)")
    assert "/v1/messages" not in paths(sent)


def test_a_request_over_a_small_window_is_never_sent():
    client, sent = recorded_anthropic("counted_medium", "model_info_small_window", "answered")
    assert checked_draft(client, SYSTEM, TEXT) == Size(
        5200, 4000, "too big for the model's window (5200 of 4000 tokens)"
    )
    assert "/v1/messages" not in paths(sent)


def test_a_model_that_does_not_say_its_window_is_held_to_the_cap():
    client, _ = recorded_anthropic("counted_huge", "model_info_no_window", "answered")
    assert isinstance(checked_draft(client, SYSTEM, TEXT), Size)
    client, _ = recorded_anthropic("counted_small", "model_info_no_window", "answered")
    assert checked_draft(client, SYSTEM, TEXT) == "Hello, breakfast on Sunday starts at 7:30."
