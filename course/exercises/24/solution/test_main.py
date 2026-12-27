"""Tests for step 2.3. The models are played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import pytest

from main import (
    OUTPUT_FORMAT,
    REPAIR_NOTE,
    TEXT_FORMAT,
    Failed,
    ForAPerson,
    Triage,
    check_message,
    check_response,
    recorded_anthropic,
    recorded_openai,
    triage_with_anthropic,
    triage_with_openai,
    validate,
    with_one_repair,
)

SPA = "Is the spa open late?"
SORTED = Triage(intent="other", urgent=False, room_number=None)
BROKE = "the reply is not a triage: intent, an unknown field"


def with_anthropic(*names: str) -> tuple[Triage | ForAPerson, list]:
    client, sent = recorded_anthropic(*names)
    return triage_with_anthropic(client, SPA), sent


def with_openai(*names: str) -> tuple[Triage | ForAPerson, list]:
    client, sent = recorded_openai(*(f"openai_{name}" for name in names))
    return triage_with_openai(client, SPA), sent


def texts_sent(request) -> list[str]:
    body = json.loads(request.content)
    if "messages" in body:
        return [block["text"] for block in body["messages"][0]["content"]]
    return [turn["content"] for turn in body["input"]]


# The schemas sent with create are the ones each SDK's parse sends.


def test_both_schemas_are_what_parse_would_send():
    client, sent = recorded_anthropic("sorted")
    client.messages.parse(
        model="claude-haiku-5-5", max_tokens=5, messages=[{"role": "user", "content": SPA}], output_format=Triage
    )
    other, sent_openai = recorded_openai("openai_sorted")
    other.responses.parse(model="gpt-6.2-sol", input=SPA, text_format=Triage)
    assert json.loads(sent[0].content)["output_config"]["format"] == OUTPUT_FORMAT
    assert json.loads(sent_openai[0].content)["text"]["format"] == TEXT_FORMAT


def test_create_sends_the_same_schemas():
    _, sent = with_anthropic("sorted")
    _, sent_openai = with_openai("sorted")
    assert json.loads(sent[0].content)["output_config"]["format"] == OUTPUT_FORMAT
    assert json.loads(sent_openai[0].content)["text"]["format"] == TEXT_FORMAT


# validate: the text of a finished reply.


def test_valid_text_is_a_triage():
    assert validate('{"intent": "other", "urgent": false, "room_number": null}') == SORTED


def test_text_that_breaks_the_schema_is_repairable_and_names_the_fields_not_the_values():
    failed = validate('{"intent": "spa", "urgent": false, "room_number": null, "spa_closes": "22:00"}')
    assert failed == Failed(BROKE, repairable=True)
    assert "spa_closes" not in failed.reason  # type: ignore[union-attr]


@pytest.mark.parametrize("ask", [with_anthropic, with_openai])
def test_the_text_yes_is_not_read_as_true(ask):
    # Triage is strict: in lax mode Pydantic would read "yes" as true, and the reply would pass.
    result, sent = ask("urgent_in_words", "urgent_in_words")
    assert (result, len(sent)) == (ForAPerson("the reply is not a triage: urgent, after one repair"), 2)


def test_two_unknown_fields_are_named_once():
    result, _ = with_anthropic("two_unknown_fields", "two_unknown_fields")
    assert result == ForAPerson("the reply is not a triage: an unknown field, after one repair")


def test_a_refusal_beside_valid_text_is_still_a_refusal():
    # The refusal is read before the text: a message that refuses and also holds a triage is not an answer.
    result, sent = with_openai("refused_with_text")
    assert (result, len(sent)) == (ForAPerson("the model refused"), 1)


def test_text_that_is_not_json_is_named_reply():
    assert validate("Hello Ada") == Failed("the reply is not a triage: reply", repairable=True)


# One request is enough: a triage, or a failure that a repair cannot fix.


@pytest.mark.parametrize("ask", [with_anthropic, with_openai])
def test_a_reply_that_keeps_to_the_schema_needs_one_request(ask):
    result, sent = ask("sorted")
    assert (result, len(sent)) == (SORTED, 1)


@pytest.mark.parametrize("ask", [with_anthropic, with_openai])
def test_a_refusal_is_never_repaired(ask):
    result, sent = ask("refused")
    assert (result, len(sent)) == (ForAPerson("the model refused"), 1)


def test_a_reply_cut_off_at_max_tokens_is_never_repaired():
    result, sent = with_anthropic("cut_off")
    assert (result, len(sent)) == (ForAPerson("the reply stopped early: max_tokens"), 1)


def test_a_paused_reply_is_never_repaired():
    result, sent = with_anthropic("paused")
    assert (result, len(sent)) == (ForAPerson("the reply stopped early: pause_turn"), 1)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("cut_off", "the reply is incomplete: max_output_tokens"),
        ("filtered", "the reply is incomplete: content_filter"),
    ],
)
def test_an_incomplete_response_is_never_repaired_even_when_its_text_parses(name, reason):
    result, sent = with_openai(name)
    assert (result, len(sent)) == (ForAPerson(reason), 1)


# One repair, with the reason, then a person.


@pytest.mark.parametrize("ask", [with_anthropic, with_openai])
def test_a_reply_that_broke_the_schema_gets_one_repair(ask):
    result, sent = ask("broke_schema", "sorted")
    assert (result, len(sent)) == (SORTED, 2)


@pytest.mark.parametrize("ask", [with_anthropic, with_openai])
def test_the_repair_sends_the_guests_message_and_the_reason_and_not_the_broken_reply(ask):
    _, sent = ask("broke_schema", "sorted")
    assert texts_sent(sent[0]) == [SPA]
    assert texts_sent(sent[1]) == [SPA, REPAIR_NOTE.format(reason=BROKE)]
    assert "spa_closes" not in sent[1].content.decode("utf-8")


def test_schema_enforcement_failed_is_discarded_and_asked_again_once():
    result, sent = with_anthropic("enforcement_failed", "sorted")
    assert (result, len(sent)) == (SORTED, 2)
    assert texts_sent(sent[1])[-1] == REPAIR_NOTE.format(reason="the provider found the reply broke the schema")


@pytest.mark.parametrize("ask", [with_anthropic, with_openai])
def test_a_repair_that_fails_again_goes_to_a_person_and_there_is_no_third_request(ask):
    # The recorded client refuses a third request, so a loop that keeps asking fails here instead of running for ever.
    result, sent = ask("broke_schema", "broke_schema")
    assert (result, len(sent)) == (ForAPerson(f"{BROKE}, after one repair"), 2)


def test_a_repair_that_is_refused_says_so():
    result, sent = with_anthropic("broke_schema", "refused")
    assert (result, len(sent)) == (ForAPerson("the model refused, after one repair"), 2)


# check_message and check_response, one rule each.


def message(stop_reason: str) -> anthropic.types.Message:
    return anthropic.types.Message.model_validate(
        {
            "id": "msg_acme_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": '{"intent": "other", "urgent": false, "room_number": null}'}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 20, "output_tokens": 12},
        }
    )


@pytest.mark.parametrize("stop_reason", ["tool_use", "stop_sequence", "model_context_window_exceeded"])
def test_any_other_stop_is_not_repaired_even_when_its_text_parses(stop_reason):
    assert check_message(message(stop_reason)) == Failed(f"the reply stopped early: {stop_reason}", repairable=False)


def test_a_finished_message_is_validated_from_all_its_text_blocks():
    split = message("end_turn").model_copy(
        update={
            "content": [
                anthropic.types.TextBlock(type="text", text='{"intent": "other", '),
                anthropic.types.TextBlock(type="text", text='"urgent": false, "room_number": null}'),
            ]
        }
    )
    assert check_message(split) == SORTED


def test_a_response_with_no_status_or_another_status_is_not_repaired():
    client, _ = recorded_openai("openai_sorted")
    response = client.responses.create(model="gpt-6.2-sol", input=SPA)
    assert check_response(response) == SORTED
    no_details = response.model_copy(update={"status": "incomplete", "incomplete_details": None})
    assert check_response(no_details) == Failed("the reply is incomplete: unknown", repairable=False)
    for status, word in [("failed", "failed"), ("in_progress", "in_progress"), (None, "unknown")]:
        other = response.model_copy(update={"status": status})
        assert check_response(other) == Failed(f"the reply did not complete: {word}", repairable=False)


# with_one_repair on attempts made in the test.


def test_with_one_repair_makes_at_most_two_attempts():
    notes: list[str | None] = []

    def always_broken(note: str | None) -> Failed:
        notes.append(note)
        assert len(notes) <= 2, "a third attempt for one message"
        return Failed("the reply is not a triage: intent", repairable=True)

    assert with_one_repair(always_broken) == ForAPerson("the reply is not a triage: intent, after one repair")
    assert notes == [None, REPAIR_NOTE.format(reason="the reply is not a triage: intent")]
