"""Tests for step 1.1. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import httpx2
import pytest

from main import BOOKING, MAX_TOKENS, MESSAGE, MODEL, SYSTEM, Reply, ask, guest_messages, recorded_client, to_reply

# What the request sends. The first two tests show what the SDK adds on its own, once guest_messages works.


def test_the_request_goes_to_the_messages_endpoint_with_the_key_and_the_api_version():
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    assert sent[0].method == "POST"
    assert sent[0].url == httpx2.URL("https://api.anthropic.com/v1/messages")
    assert sent[0].headers["authorization"] == "Bearer test-key-not-real"
    assert sent[0].headers["anthropic-version"] == "2026-10-21"


def test_the_sdk_also_says_which_computer_and_python_sent_the_request():
    # Not personal, and still worth knowing: every request names the SDK, the operating system and the Python version.
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    for header in ("user-agent", "x-stainless-os", "x-stainless-arch", "x-stainless-runtime-version"):
        assert sent[0].headers[header]


def test_the_body_holds_the_model_the_limit_the_system_prompt_and_one_user_turn():
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    body = json.loads(sent[0].content)
    assert body == {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": SYSTEM,
        "messages": [
            {
                "role": "user",
                "content": f"Guest's first name: Ada\nRoom type: double room with a river view\n\n{MESSAGE}",
            }
        ],
    }


def test_guest_messages_uses_the_booking_it_is_given():
    booking = BOOKING.model_copy(update={"first_name": "Grace", "room_type": "single room"})
    assert guest_messages(booking, "Is there parking?") == [
        {"role": "user", "content": "Guest's first name: Grace\nRoom type: single room\n\nIs there parking?"}
    ]


@pytest.mark.parametrize(
    "field", ["booking_id", "last_name", "email", "phone", "card_last_four", "room_number", "arrival", "notes"]
)
def test_nothing_else_from_the_booking_leaves_the_hotel(field):
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    value = str(getattr(BOOKING, field))
    assert value not in sent[0].content.decode("utf-8"), f"{field} was sent to the provider"


def test_the_allergy_in_the_notes_is_never_sent():
    # Health information is the most sensitive thing in the record, and the answer about breakfast does not need it.
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    assert "nuts" not in sent[0].content.decode("utf-8")


# to_reply: our own Reply from a Message.


def reply_to(name: str) -> Reply:
    client, _ = recorded_client(name)
    return to_reply(ask(client, BOOKING, MESSAGE))


def test_a_finished_reply_is_an_answer_with_its_usage_and_request_id():
    assert reply_to("answered") == Reply(
        text="Hello Ada, breakfast on Sunday starts at 7:30 in the river room. Enjoy your stay!",
        finished=True,
        stopped_because="end_turn",
        input_tokens=96,
        output_tokens=24,
        request_id="req_acme_recorded_01",
    )


def test_every_text_block_is_read_and_a_thinking_block_is_not_text():
    reply = reply_to("thought_first")
    assert reply.text == (
        "Hello Ada, I do not have Sunday's breakfast times to hand. "
        "The front desk will confirm them for you this evening."
    )
    assert "facts I was given" not in reply.text


def test_a_request_for_a_tool_is_not_an_answer():
    reply = reply_to("asks_for_tool")
    assert (reply.finished, reply.stopped_because, reply.text) == (False, "tool_use", "")


@pytest.mark.parametrize(
    ("name", "stopped_because"),
    [("paused", "pause_turn"), ("cut_off", "max_tokens"), ("too_long", "model_context_window_exceeded")],
)
def test_a_reply_that_did_not_finish_carries_no_text(name, stopped_because):
    reply = reply_to(name)
    assert (reply.finished, reply.stopped_because, reply.text) == (False, stopped_because, "")


def test_output_tokens_are_counted_even_when_the_reply_did_not_finish():
    # A reply cut off at the limit is still charged for every token it wrote.
    assert reply_to("cut_off").output_tokens == MAX_TOKENS


def test_input_tokens_include_the_tokens_read_from_the_cache():
    reply = reply_to("cached")
    assert (reply.input_tokens, reply.output_tokens) == (12 + 1800, 14)


# Replies made in the test itself: one rule each.


def made(**changes: object) -> anthropic.types.Message:
    body: dict[str, object] = {
        "id": "msg_acme_test",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": "Hello."}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 20, "output_tokens": 3},
        **changes,
    }
    return anthropic.types.Message.model_validate(body)


@pytest.mark.parametrize("stop_reason", ["refusal", "stop_sequence", "schema_enforcement_failed"])
def test_any_stop_other_than_end_turn_is_not_an_answer(stop_reason):
    # stop_sequence too: this course sets no stop sequences, so a reply that stops on one is not the answer asked for.
    reply = to_reply(made(stop_reason=stop_reason, stop_sequence="###" if stop_reason == "stop_sequence" else None))
    assert (reply.finished, reply.stopped_because, reply.text) == (False, stop_reason, "")


def test_a_missing_stop_reason_is_unknown_and_not_an_answer():
    reply = to_reply(made(stop_reason=None))
    assert (reply.finished, reply.stopped_because) == (False, "unknown")


def test_usage_without_cache_fields_counts_the_input_tokens_alone():
    reply = to_reply(made(usage={"input_tokens": 20, "output_tokens": 3}))
    assert (reply.input_tokens, reply.output_tokens) == (20, 3)


def test_usage_comes_from_the_reply_not_from_a_fixed_number():
    reply = to_reply(made(usage={"input_tokens": 41, "output_tokens": 7, "cache_creation_input_tokens": 500}))
    assert (reply.input_tokens, reply.output_tokens) == (541, 7)


def test_a_message_built_without_a_reply_has_no_request_id():
    assert to_reply(made()).request_id is None
