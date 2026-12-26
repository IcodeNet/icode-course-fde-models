"""Tests for step 1.2. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import httpx2
import pytest
from openai.types.responses import Response

from main import (
    BOOKING,
    INSTRUCTIONS,
    MAX_OUTPUT_TOKENS,
    MESSAGE,
    MODEL,
    Reply,
    ask,
    guest_input,
    recorded_client,
    to_reply,
)

# ask: the request.


def test_the_request_goes_to_the_responses_endpoint_with_the_key():
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    assert sent[0].method == "POST"
    assert sent[0].url == httpx2.URL("https://api.openai.com/v1/responses")
    assert sent[0].headers["authorization"] == "Bearer test-key-not-real"


def test_the_body_holds_instructions_input_the_limit_and_store_false():
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    assert json.loads(sent[0].content) == {
        "model": MODEL,
        "instructions": INSTRUCTIONS,
        "input": guest_input(BOOKING, MESSAGE),
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "store": False,
    }


def test_the_reply_is_not_kept_on_the_providers_side():
    # store defaults to true when it is left out: the SDK's own description says the response is then kept for at
    # least 30 days. A one-off draft says no.
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    assert json.loads(sent[0].content)["store"] is False


@pytest.mark.parametrize(
    "value", ["Lovelock", "ada.lovelock@example.com", "7946", "4242", "214", "ACME-RV-0417", "nuts"]
)
def test_nothing_else_from_the_booking_leaves_the_hotel(value):
    client, sent = recorded_client("answered")
    ask(client, BOOKING, MESSAGE)
    assert value not in sent[0].content.decode("utf-8")


def test_ask_returns_the_sdks_response():
    client, _ = recorded_client("answered")
    assert isinstance(ask(client, BOOKING, MESSAGE), Response)


# to_reply: the same Reply from a Response.


def reply_to(name: str) -> Reply:
    client, _ = recorded_client(name)
    return to_reply(ask(client, BOOKING, MESSAGE))


def test_a_completed_reply_is_an_answer_with_its_usage_and_request_id():
    assert reply_to("answered") == Reply(
        text="Hello Ada, breakfast on Sunday starts at 7:30 in the river room. Enjoy your stay!",
        finished=True,
        stopped_because="completed",
        input_tokens=88,
        output_tokens=24,
        request_id="req_acme_recorded_01",
    )


def test_a_reasoning_item_is_not_text():
    reply = reply_to("thought_first")
    assert reply.text == (
        "Hello Ada, I do not have Sunday's breakfast times to hand. "
        "The front desk will confirm them for you this evening."
    )
    assert "No times were given" not in reply.text and "Checking which facts" not in reply.text


def test_output_tokens_already_count_the_reasoning_tokens():
    assert reply_to("thought_first").output_tokens == 61


def test_an_incomplete_reply_carries_no_text_and_says_why():
    reply = reply_to("cut_off")
    assert (reply.finished, reply.stopped_because, reply.text) == (False, "incomplete: max_output_tokens", "")
    assert reply.output_tokens == MAX_OUTPUT_TOKENS


def test_a_completed_reply_that_holds_a_refusal_is_not_an_answer():
    reply = reply_to("refused")
    assert (reply.finished, reply.stopped_because, reply.text) == (False, "refusal", "")


def test_a_failed_reply_names_its_error_code():
    reply = reply_to("failed")
    assert (reply.finished, reply.stopped_because, reply.text) == (False, "failed: server_error", "")


def test_cached_tokens_are_part_of_the_input_tokens_already():
    # Unlike the Messages API, input_tokens is the total, and cached_tokens is a breakdown of it.
    reply = reply_to("cached")
    assert (reply.input_tokens, reply.output_tokens) == (1812, 14)


# Replies made in the test itself: one rule each.


def made(**changes: object) -> Response:
    body: dict[str, object] = {
        "id": "resp_acme_test",
        "object": "response",
        "created_at": 1800000000,
        "model": MODEL,
        "status": "completed",
        "output": [
            {
                "type": "message",
                "id": "msg_acme_test",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "Hello.", "annotations": []}],
            }
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        **changes,
    }
    return Response.model_validate(body)


@pytest.mark.parametrize("status", ["in_progress", "queued", "cancelled"])
def test_any_status_other_than_completed_is_not_an_answer(status):
    reply = to_reply(made(status=status))
    assert (reply.finished, reply.stopped_because, reply.text) == (False, status, "")


def test_an_incomplete_reply_with_no_details_is_incomplete_for_an_unknown_reason():
    assert to_reply(made(status="incomplete")).stopped_because == "incomplete: unknown"


def test_a_failed_reply_with_no_error_fails_for_an_unknown_reason():
    assert to_reply(made(status="failed")).stopped_because == "failed: unknown"


def test_a_reply_with_no_status_is_unknown_and_not_an_answer():
    reply = to_reply(made(status=None))
    assert (reply.finished, reply.stopped_because) == (False, "unknown")


def test_a_reply_with_no_usage_counts_no_tokens():
    reply = to_reply(made())
    assert (reply.input_tokens, reply.output_tokens, reply.request_id) == (0, 0, None)
