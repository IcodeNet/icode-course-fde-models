"""Tests for step 2.2. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import pytest
from pydantic import BaseModel, ConfigDict, Field

from main import (
    INSTRUCTIONS,
    MAX_OUTPUT_TOKENS,
    MODEL,
    ForAPerson,
    Triage,
    ask_for_triage,
    read_triage,
    recorded_client,
    sent_schema,
    strict_problems,
    triage,
)

PARKING = "Can I park my car at the hotel on Friday night?"
FIELDS = ["intent", "urgent", "room_number"]


def sent_body(name: str = "sorted") -> dict:
    client, sent = recorded_client(name)
    ask_for_triage(client, PARKING)
    return json.loads(sent[0].content)


# What the request sends.


def test_the_request_goes_to_the_responses_api_with_store_off():
    client, sent = recorded_client("sorted")
    ask_for_triage(client, PARKING)
    assert str(sent[0].url) == "https://api.openai.com/v1/responses"
    body = json.loads(sent[0].content)
    assert {key: body[key] for key in ("model", "instructions", "input", "max_output_tokens", "store")} == {
        "model": MODEL,
        "instructions": INSTRUCTIONS,
        "input": PARKING,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "store": False,
    }


def test_the_schema_travels_in_text_format_named_after_the_class_and_strict():
    text_format = sent_body()["text"]["format"]
    assert (text_format["type"], text_format["name"], text_format["strict"]) == ("json_schema", "Triage", True)


def test_the_strict_schema_says_exactly_what_the_class_says():
    schema = sent_body()["text"]["format"]["schema"]
    assert schema == Triage.model_json_schema()
    assert (list(schema["properties"]), schema["required"], schema["additionalProperties"]) == (FIELDS, FIELDS, False)


# What comes back.


def sort(name: str) -> Triage | ForAPerson:
    client, _ = recorded_client(name)
    return triage(client, PARKING)


def test_a_completed_reply_is_a_triage():
    assert sort("sorted") == Triage(intent="parking", urgent=False, room_number=None)
    assert sort("urgent_room") == Triage(intent="complaint", urgent=True, room_number="214")


def test_a_reasoning_item_before_the_message_is_not_the_triage():
    assert sort("thought_first") == Triage(intent="parking", urgent=False, room_number=None)


def test_a_refusal_has_no_parsed_output_and_goes_to_a_person():
    assert sort("refused") == ForAPerson("the model refused")


def test_an_incomplete_reply_is_not_a_triage_even_when_its_text_parses():
    assert sort("filtered") == ForAPerson("the reply is incomplete: content_filter")


def test_a_failed_reply_goes_to_a_person():
    assert sort("failed") == ForAPerson("the reply did not complete: failed")


def test_a_completed_reply_with_no_final_answer_holds_no_triage():
    assert sort("no_answer") == ForAPerson("the reply holds no triage")


def test_a_reply_cut_off_at_the_limit_fails_validation_inside_parse():
    # parse validates the text before it returns, so the status is never seen: step 2.3 reads it first.
    assert sort("cut_off") == ForAPerson("the reply is not a triage")


def test_a_field_the_class_does_not_have_is_refused():
    assert sort("extra_field") == ForAPerson("the reply is not a triage")


def test_read_triage_reads_the_status_and_the_reason_from_the_response():
    client, _ = recorded_client("sorted")
    response = ask_for_triage(client, PARKING)
    incomplete = response.model_copy(update={"status": "incomplete", "incomplete_details": None})
    assert read_triage(incomplete) == ForAPerson("the reply is incomplete: unknown")
    no_status = response.model_copy(update={"status": None})
    assert read_triage(no_status) == ForAPerson("the reply did not complete: unknown")
    assert read_triage(response.model_copy(update={"status": "in_progress"})) == ForAPerson(
        "the reply did not complete: in_progress"
    )


# What a strict schema cannot keep. These classes are made in the test.


class WithOptionalNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: str
    note: str | None = None


class WithNights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nights: int = 1


class WithTags(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tags: list[str] = Field(default_factory=list)


class AllowsExtras(BaseModel):
    model_config = ConfigDict(extra="allow")
    intent: str


class IgnoresExtras(BaseModel):
    intent: str


def test_the_sdk_makes_an_optional_field_required_and_drops_its_none_default():
    schema = sent_schema(WithOptionalNote)["schema"]
    assert schema["required"] == ["intent", "note"]
    assert "default" not in schema["properties"]["note"]


def test_the_sdk_keeps_a_default_that_is_not_none():
    assert sent_schema(WithNights)["schema"]["properties"]["nights"]["default"] == 1


def test_the_sdk_keeps_a_class_that_allows_extra_fields_open():
    assert sent_schema(AllowsExtras)["schema"]["additionalProperties"] is True


def test_triage_has_nothing_a_strict_schema_cannot_keep():
    assert strict_problems(Triage) == []


@pytest.mark.parametrize(
    ("model", "problems"),
    [
        (WithOptionalNote, ["note: has a default, and a strict schema makes every field required"]),
        (WithNights, ["nights: has a default, and a strict schema makes every field required"]),
        (WithTags, ["tags: has a default, and a strict schema makes every field required"]),
        (AllowsExtras, ["extra fields: the class does not refuse them"]),
        (IgnoresExtras, ["extra fields: the class does not refuse them"]),
    ],
)
def test_strict_problems_names_each_problem(model, problems):
    assert strict_problems(model) == problems


def test_strict_problems_lists_the_extras_first_then_each_field_in_order():
    class Loose(BaseModel):
        late: bool = False
        intent: str
        note: str | None = None

    assert strict_problems(Loose) == [
        "extra fields: the class does not refuse them",
        "late: has a default, and a strict schema makes every field required",
        "note: has a default, and a strict schema makes every field required",
    ]
