"""Tests for step 5.1. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import anthropic
import httpx2
import pytest

from main import CONNECT_SECONDS, GUEST_READ_SECONDS, GUEST_RETRIES, ask, asked_wait, guest_facing, recorded_client


def timeout_sent(request: httpx2.Request) -> dict:
    """The timeout the SDK gave this request, as httpx2 carries it."""
    return request.extensions["timeout"]


# What the SDK does on its own.


def test_by_default_the_sdk_tries_a_500_three_times_and_waits_ten_minutes_to_read():
    client, sent = recorded_client("server_error")
    with pytest.raises(anthropic.InternalServerError):
        ask(client, "Hello")
    assert len(sent) == 3
    assert timeout_sent(sent[0])["read"] == 600 and timeout_sent(sent[0])["connect"] == 5.0


def test_the_sdk_never_retries_a_wrong_key():
    client, sent = recorded_client("unauthorized")
    with pytest.raises(anthropic.AuthenticationError):
        ask(client, "Hello")
    assert len(sent) == 1


def test_the_sdk_stops_when_the_reply_says_not_to_retry():
    client, sent = recorded_client("told_not_to_retry")
    with pytest.raises(anthropic.InternalServerError):
        ask(client, "Hello")
    assert len(sent) == 1


# guest_facing: a copy with a short timeout and one retry.


def test_a_guest_facing_call_waits_twenty_seconds_to_read_and_five_to_connect():
    client, sent = recorded_client("answered")
    ask(guest_facing(client), "Hello")
    assert timeout_sent(sent[0]) == {
        "connect": CONNECT_SECONDS,
        "read": GUEST_READ_SECONDS,
        "write": GUEST_READ_SECONDS,
        "pool": GUEST_READ_SECONDS,
    }


def test_a_guest_facing_call_retries_once():
    client, sent = recorded_client("overloaded")
    with pytest.raises(anthropic.OverloadedError):
        ask(guest_facing(client), "Hello")
    assert len(sent) == 1 + GUEST_RETRIES


def test_the_copy_leaves_the_original_client_as_it_was():
    client, _ = recorded_client("answered")
    guest = guest_facing(client)
    assert (guest.timeout.read, guest.max_retries) == (GUEST_READ_SECONDS, GUEST_RETRIES)  # type: ignore[union-attr]
    assert (client.timeout.read, client.max_retries) == (600, 2)  # type: ignore[union-attr]


def test_one_failure_then_an_answer_is_the_answer():
    client, sent = recorded_client("server_error", "answered")
    assert ask(guest_facing(client), "Hello").content[0].text.startswith("Hello Ada")  # type: ignore[union-attr]
    assert len(sent) == 2


# asked_wait: the wait a reply asks for.


@pytest.mark.parametrize(
    ("headers", "seconds"),
    [
        ({"retry-after-ms": "1500"}, 1.5),
        ({"retry-after": "3"}, 3.0),
        ({"retry-after": "2.5"}, 2.5),
        ({"retry-after-ms": "250", "retry-after": "9"}, 0.25),
        ({"retry-after-ms": "soon", "retry-after": "4"}, 4.0),
        ({"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, None),
        ({"retry-after": "0"}, None),
        ({"retry-after": "inf"}, None),
        ({"retry-after-ms": "nan"}, None),
        ({"retry-after-ms": "-5", "retry-after": "3"}, None),
        ({}, None),
    ],
)
def test_asked_wait_reads_milliseconds_first_then_seconds(headers, seconds):
    assert asked_wait(httpx2.Headers(headers)) == seconds
