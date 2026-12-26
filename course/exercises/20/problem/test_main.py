"""Tests for step 2.1. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import httpx2
import pytest

from main import MAX_TOKENS, MODEL, SYSTEM, ForAPerson, Triage, ask_for_triage, read_triage, recorded_client, triage

PARKING = "Can I park my car at the hotel on Friday night?"
FIELDS = ["intent", "urgent", "room_number"]


def sent_body(name: str = "sorted") -> dict:
    client, sent = recorded_client(name)
    ask_for_triage(client, PARKING)
    return json.loads(sent[0].content)


def sent_schema() -> dict:
    return sent_body()["output_config"]["format"]["schema"]


# What the request sends: the schema the SDK builds from Triage.


def test_the_request_carries_the_model_the_limit_the_system_prompt_and_the_guests_text_only():
    body = sent_body()
    assert {key: body[key] for key in ("model", "max_tokens", "system", "messages")} == {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": PARKING}],
    }


def test_the_schema_travels_in_output_config_as_a_json_schema():
    assert sent_body()["output_config"]["format"]["type"] == "json_schema"


def test_the_schema_has_the_three_fields_and_allows_no_others():
    schema = sent_schema()
    assert list(schema["properties"]) == FIELDS
    assert schema["additionalProperties"] is False


def test_every_field_is_required_so_the_model_cannot_leave_one_out():
    assert sent_schema()["required"] == FIELDS


def test_the_room_may_be_null_but_is_never_left_to_a_default():
    room = sent_schema()["properties"]["room_number"]
    assert room["anyOf"] == [{"type": "string"}, {"type": "null"}]
    # The SDK treats a default as a keyword the API does not support, and moves it into the description: none here.
    assert "{default" not in json.dumps(sent_schema())


def test_the_class_docstring_goes_to_the_provider_as_the_schemas_description():
    assert sent_schema()["description"] == Triage.__doc__


def test_each_field_has_exactly_its_type():
    assert sent_schema()["properties"] == {
        "intent": {"enum": ["booking", "parking", "breakfast", "complaint", "other"], "title": "Intent"},
        "urgent": {"type": "boolean", "title": "Urgent"},
        "room_number": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Room Number"},
    }


# What comes back.


def sort(name: str) -> Triage | ForAPerson:
    client, _ = recorded_client(name)
    return triage(client, PARKING)


def test_a_reply_that_keeps_to_the_schema_is_a_triage():
    assert sort("sorted") == Triage(intent="parking", urgent=False, room_number=None)


def test_the_room_the_guest_names_is_read_as_text():
    assert sort("urgent_room") == Triage(intent="complaint", urgent=True, room_number="214")


@pytest.mark.parametrize(
    "name",
    [
        "extra_field",  # a field Triage does not have
        "missing_room",  # room_number left out instead of null
        "lax_urgent",  # the text "true" instead of true
        "unknown_intent",  # an intent the hotel does not have
    ],
)
def test_a_reply_that_does_not_keep_to_the_schema_goes_to_a_person(name):
    # The API enforces the schema; these replies show why the class keeps the same rules on our side.
    assert sort(name) == ForAPerson("the reply is not a triage")


def test_a_reply_cut_off_at_max_tokens_fails_validation_inside_parse():
    # parse validates the text before it returns, so the stop_reason is never seen: step 2.3 reads it first.
    assert sort("cut_off") == ForAPerson("the reply is not a triage")


def test_a_refusal_in_words_also_fails_validation_inside_parse():
    assert sort("refused_in_words") == ForAPerson("the reply is not a triage")


# read_triage on replies made in the test.


def parsed(stop_reason: str, content: list[dict]) -> anthropic.types.ParsedMessage[Triage]:
    body = {
        "id": "msg_acme_test",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 20, "output_tokens": 12},
    }
    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json=body))),
        max_retries=0,
    )
    return ask_for_triage(client, PARKING)


VALID = {"type": "text", "text": '{"intent": "parking", "urgent": false, "room_number": null}'}


@pytest.mark.parametrize("stop_reason", ["tool_use", "pause_turn", "max_tokens", "refusal", "stop_sequence"])
def test_a_reply_that_did_not_finish_is_not_a_triage_even_when_its_text_parses(stop_reason):
    assert read_triage(parsed(stop_reason, [VALID])) == ForAPerson(f"the reply stopped early: {stop_reason}")


def test_a_finished_reply_with_no_text_holds_no_triage():
    assert read_triage(parsed("end_turn", [])) == ForAPerson("the reply holds no triage")


def test_a_thinking_block_before_the_text_is_not_the_triage():
    thinking = {"type": "thinking", "thinking": "A question about parking.", "signature": "sig_acme_test"}
    assert read_triage(parsed("end_turn", [thinking, VALID])) == Triage(
        intent="parking", urgent=False, room_number=None
    )


def test_read_triage_returns_the_parsed_output():
    assert read_triage(parsed("end_turn", [VALID])) == Triage(intent="parking", urgent=False, room_number=None)


def test_a_triage_cannot_be_changed_after_it_is_read():
    with pytest.raises(Exception, match="frozen"):
        sort("sorted").urgent = True  # type: ignore[misc,union-attr]
