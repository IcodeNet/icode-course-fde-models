# Rules the schema cannot hold

## Concept

Steps 2.1 to 2.3 make the reply keep to a shape: an intent from the list, a boolean, a room as text or `null`. A reply can keep to all of that and still be wrong. The guest writes about room 215, and the second floor ends at 214. The model reads "the night of 10 January" as a booking for a day that has already gone. This step's schema says what type each value has, and nothing about which rooms the hotel has or what day it is today. Only the hotel knows those facts, and they change: a room closes for repairs, and today moves on.

This step checks those rules in code, with **Pydantic validators** that take the hotel's own facts as an argument. Course 1's [step 2.2](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/22/README.md) teaches validators and safe validation errors; this step uses them for a model's reply, where the rule is simple: the facts come from the hotel's code, never from the reply.

## Theory

**What the schema says, and what it cannot.** `Triage` has a new field, `stay_date`, the day the guest asks about, or `None`. Its schema says that `room_number` is text or `null`, and that `stay_date` is a string in the `date` format or `null` (the tests read both). Nothing in it says "one of these 34 rooms" or "not before today". A schema could list the rooms, as an `enum` built from the hotel's list for each request, and the SDK keeps an `enum` (step 2.1's intents are one). This step keeps the facts out of the schema and checks them in code instead: the check is needed anyway, because a reply from an endpoint that does not enforce the schema, or a recording, can break it; the hotel's list stays out of every request; and JSON Schema's standard keywords compare numbers and lengths, not dates, so "not before today" has no standard keyword for it (an `enum` of dates or a pattern could encode it, rebuilt every day). Even a rule that a schema can write, such as a minimum and a maximum for a number of nights (`Field(ge=1, le=30)`), does not reach the model as a rule: step 2.1 showed that anthropic 2.25.0 moves such keywords into the field's description, where the model *might* follow them. A rule that matters is checked in code.

**Facts passed in, as the validation context.** Pydantic lets the caller pass any object as the `context` of a validation, and every validator receives it in `info.context` ([Pydantic: validation context](https://docs.pydantic.dev/latest/concepts/validators/#validation-context)):

```python
Triage.model_validate_json(text, context=HotelFacts(rooms=ROOMS, today=date(2027, 1, 15)))
```

`HotelFacts` holds the hotel's rooms and today's date where the hotel is. The two validators you write read them through the given `hotel_facts(info)`:

- `room_exists`: a room the guest names must be in `facts.rooms`. "215" looks like a room, and the hotel has no room 215; only the hotel's list can say so, so the validator never judges a room by how it looks.
- `not_past`: a day the guest asks about must be today or later. Today is `facts.today`, never `date.today()`: the computer's clock can be in another time zone from the hotel, a test that uses it gives a different answer tomorrow, and the service decides what today is in one place.

**No facts, no trust.** `hotel_facts` raises when no facts were passed, so a `Triage` with a room or a date cannot be read without them. That has a consequence for step 2.1's `parse`: the SDK validates with the class and no context (`lib/_parse/_response.py`), so these validators would refuse every reply that names a room, inside `parse` (`tests/test_sdks.py` shows it). This step calls `create` with the schema, as step 2.3 does, reads `stop_reason` first, and validates with the facts itself.

**What the reason says.** A reply that fails is "the reply is not a triage: room_number", by field name only, as in step 0.2. The value the reply gave, such as the room number, is not repeated: reasons go into logs and onto screens, and the reply chose that value.

**Where this sits.** A room that does not exist is a reason to ask a person, not to guess the nearest room. Whether a booking is *the guest's own* is a different question, and step 3.3 checks it in code before a tool reads the booking. Whether a message is safe to answer at all will be decided by plain-code hand-over rules in the capstone (step 8.2), never by the triage.

## Check questions

```question
id: what-schema-cannot
prompt: Which of these does this step's Triage schema hold the model to?
options:
  - The room is one of the hotel's 34 rooms
  - The room is text or null
  - The date is not before today
answer: The room is text or null
explanation: >-
  This step's schema says only that the room is text or null and the date is a date or null. A schema could list the
  rooms in an enum built from the hotel's list, but this one does not, and no standard keyword compares a date with
  today; the validators check both with the facts passed in at the time of the call.
```

```question
id: looks-like-room
prompt: A reply names room "215". The hotel's second floor ends at 214. What should room_exists do?
options:
  - Accept it, because it has three digits like every room
  - Refuse it, because it is not in the hotel's list of rooms
  - Change it to 214, the nearest room
answer: Refuse it, because it is not in the hotel's list of rooms
explanation: >-
  Looking like a room is not being one. Only the hotel's list says which rooms exist, and a wrong room goes to a person;
  the code never guesses the room the guest meant.
```

```question
id: today-from-facts
prompt: Why does not_past use facts.today instead of date.today()?
options:
  - Because date.today() is slower
  - So that today is the hotel's day, decided in one place, and the tests give the same answer every day
  - Because Pydantic cannot call date.today() inside a validator
answer: So that today is the hotel's day, decided in one place, and the tests give the same answer every day
explanation: >-
  The computer's clock can be in another time zone from the hotel, and a test that reads it changes its answer as days
  pass. The service passes today in, as it passes the rooms.
```

```question
id: no-context
prompt: Triage is read without any HotelFacts, and the reply names room 214. What happens?
options:
  - The room is accepted, because there is nothing to check it against
  - Validation fails, because a validator never passes a value it could not check
  - Pydantic skips the validator
answer: Validation fails, because a validator never passes a value it could not check
explanation: >-
  hotel_facts raises when no facts were passed. A check that passes when it has nothing to check against is no check:
  a missing argument would quietly turn it off.
```

```question
id: parse-no-context
prompt: In your own words, why does this step not use messages.parse(output_format=Triage)?
answer: >-
  parse validates the reply with the class but passes no context, so validators that need the hotel's facts refuse
  every reply that names a room or a date. The code calls create with the same schema and validates with the facts
  itself, after reading the stop reason.
explanation: >-
  tests/test_sdks.py shows that a validator needing context fails inside parse, for both SDKs. Step 2.3 already reads
  the stop reason first, so this costs nothing more.
```

## Hands-on

`main.py` holds `HotelFacts`, the hotel's rooms, `TONIGHT` (the facts for a fixed day, so the examples give the same answer whenever they run), `hotel_facts`, `Triage` with its two validators to write, `ask`, `field_name`, `recorded_client` and `schema_of`. Read `test_main.py` first, then write three things:

- `Triage.room_exists`, the room checked against `facts.rooms`;
- `Triage.not_past`, the date checked against `facts.today`;
- `read_triage(message, facts)`, `stop_reason` first, then the text validated with the facts as the context.

Press **Run tests**. Red at the start is normal. Three tests pass from the start: they read the schema through the given `schema_of`, and show what it says and what it leaves to the validators.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/26   # this step's folder: 26 is step 2.4
python main.py
```

## Recap and next

The schema holds the shape; the hotel's facts hold the rest. Validators take the rooms and today's date as the validation context, refuse a value they cannot check, and judge a room by the hotel's list, never by how it looks. **Next:** the recap goes back over Module 2, and Module 3 lets the model ask the hotel's systems for the facts it does not have.
