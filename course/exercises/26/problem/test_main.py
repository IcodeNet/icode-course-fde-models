"""Tests for step 2.4. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json
from datetime import date

import anthropic
import pytest
from pydantic import BaseModel, Field, ValidationError

from main import ROOMS, TONIGHT, ForAPerson, HotelFacts, Triage, ask, read_triage, recorded_client, schema_of

TEXT = "Can I add a night to my booking?"


def expected(**fields: object) -> Triage:
    # The literal values a test expects, built without running the validators, so a validator that changes or drops
    # a value it accepts cannot make both sides of a comparison wrong in the same way.
    return Triage.model_construct(**fields)  # type: ignore[arg-type]


def read(name: str, facts: HotelFacts = TONIGHT) -> Triage | ForAPerson:
    client, _ = recorded_client(name)
    return read_triage(ask(client, TEXT), facts)


# The room: one of the hotel's, from the facts passed in.


def test_a_room_the_hotel_has_is_accepted():
    assert read("real_room") == expected(intent="complaint", urgent=True, room_number="214", stay_date=None)


@pytest.mark.parametrize("name", ["no_such_room", "looks_like_room"])
def test_a_room_the_hotel_does_not_have_goes_to_a_person(name):
    # 215 looks like a room on the second floor, which ends at 214: only the hotel's own list can say.
    assert read(name) == ForAPerson("the reply is not a triage: room_number")


def test_the_rooms_come_from_the_facts_passed_in_not_from_a_list_in_the_code():
    with_a_new_wing = HotelFacts(rooms=ROOMS | {"999"}, today=TONIGHT.today)
    assert read("no_such_room", with_a_new_wing) == expected(
        intent="complaint", urgent=True, room_number="999", stay_date=None
    )
    without_214 = HotelFacts(rooms=ROOMS - {"214"}, today=TONIGHT.today)
    assert read("real_room", without_214) == ForAPerson("the reply is not a triage: room_number")


# The date: today or later, by the facts passed in.


def test_a_date_after_today_is_accepted():
    assert read("future_date") == expected(
        intent="booking", urgent=False, room_number=None, stay_date=date(2027, 1, 20)
    )


def test_today_is_not_in_the_past():
    assert read("today_date") == expected(intent="booking", urgent=False, room_number=None, stay_date=date(2027, 1, 15))


def test_a_date_before_today_goes_to_a_person():
    assert read("past_date") == ForAPerson("the reply is not a triage: stay_date")


def test_today_comes_from_the_facts_not_from_the_computers_clock():
    # Years from now by the computer's clock, 20 January 2027 is still in the future for these facts, and the other
    # way round: today is whatever the facts say.
    later = HotelFacts(rooms=ROOMS, today=date(2031, 6, 1))
    assert read("future_date", later) == ForAPerson("the reply is not a triage: stay_date")
    earlier = HotelFacts(rooms=ROOMS, today=date(2027, 1, 1))
    assert read("past_date", earlier) == expected(
        intent="booking", urgent=False, room_number=None, stay_date=date(2027, 1, 10)
    )


def test_each_wrong_field_is_named_once_and_no_value_from_the_reply_is():
    result = read("both_wrong")
    assert result == ForAPerson("the reply is not a triage: room_number, stay_date")
    assert "999" not in result.reason  # type: ignore[union-attr]


# No facts, no trust.


def test_a_triage_read_without_the_hotels_facts_is_refused():
    with pytest.raises(ValidationError):
        Triage.model_validate_json('{"intent": "complaint", "urgent": true, "room_number": "214", "stay_date": null}')
    with pytest.raises(ValidationError):
        Triage.model_validate_json(
            '{"intent": "booking", "urgent": false, "room_number": null, "stay_date": "2099-01-01"}'
        )


def test_a_reply_with_neither_room_nor_date_needs_no_facts():
    text = '{"intent": "parking", "urgent": false, "room_number": null, "stay_date": null}'
    assert Triage.model_validate_json(text) == expected(
        intent="parking", urgent=False, room_number=None, stay_date=None
    )


def test_the_stop_reason_comes_first():
    assert read("cut_off") == ForAPerson("the reply stopped early: max_tokens")


def test_a_reply_that_breaks_the_schema_is_named_by_field():
    client, _ = recorded_client("real_room")
    message = ask(client, TEXT)
    broken = message.model_copy(
        update={"content": [anthropic.types.TextBlock(type="text", text='{"intent": "spa", "urgent": false}')]}
    )
    assert read_triage(broken, TONIGHT) == ForAPerson("the reply is not a triage: intent, room_number, stay_date")


def test_the_text_of_every_text_block_is_read():
    client, _ = recorded_client("real_room")
    message = ask(client, TEXT)
    split = message.model_copy(
        update={
            "content": [
                anthropic.types.TextBlock(type="text", text='{"intent": "complaint", "urgent": true, '),
                anthropic.types.TextBlock(type="text", text='"room_number": "214", "stay_date": null}'),
            ]
        }
    )
    assert read_triage(split, TONIGHT) == expected(intent="complaint", urgent=True, room_number="214", stay_date=None)


# What the schema can and cannot say.


def test_the_schema_says_a_room_is_text_and_a_date_is_a_date_and_nothing_about_which():
    properties = schema_of(Triage)["properties"]
    assert properties["room_number"]["anyOf"] == [{"type": "string"}, {"type": "null"}]
    assert properties["stay_date"]["anyOf"] == [{"type": "string", "format": "date"}, {"type": "null"}]


def test_a_rule_written_as_a_field_constraint_reaches_the_model_only_as_a_description():
    class Stay(BaseModel):
        nights: int = Field(ge=1, le=30)

    nights = schema_of(Stay)["properties"]["nights"]
    assert "minimum" not in nights and "maximum" not in nights
    assert nights["description"] == "{maximum: 30, minimum: 1}"


def test_the_request_sends_the_schema_and_only_the_guests_text():
    client, sent = recorded_client("real_room")
    ask(client, TEXT)
    body = json.loads(sent[0].content)
    assert body["output_config"]["format"]["schema"] == schema_of(Triage)
    assert body["messages"] == [{"role": "user", "content": TEXT}]
