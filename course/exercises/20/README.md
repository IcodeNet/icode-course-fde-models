# A schema from a Pydantic class, with the Anthropic SDK

## Concept

Step 0.2 asks for JSON in the system prompt, and that evening's replies wrap it in words, choose an intent the hotel does not have, and write the text `"no"` where a `true` or `false` belongs. The safe version sends each of them to a person. Module 1 then reads every part of a reply. One thing is still unsolved: a prompt that asks for JSON is only a request, and nothing in the request says what shape the answer must have.

This step puts the shape in the request itself. The Anthropic SDK's `messages.parse` takes a Pydantic class as `output_format`, turns it into a JSON schema, and sends it in `output_config.format`, for the API to hold the reply's text to. Anthropic calls this **structured outputs** ([guide](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)); when the reply does not keep to the schema, the stop reason `schema_enforcement_failed` says so, and step 2.3 handles it. The same class then validates the text that comes back, so one class is both the shape you ask for and the check on what you get. Pydantic models and safe validation errors are course 1's [step 2.1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/20/README.md) and [step 2.2](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/22/README.md); this step uses them and does not teach them again.

## Theory

**From a class to a schema.** A **JSON schema** is a description, itself written in JSON, of what a piece of JSON may hold: which fields, of which types, and which of them must be there. Pydantic writes one for any model (`Triage.model_json_schema()`), and the SDK adjusts it before sending it. The tests read the request that `httpx2.MockTransport` receives, so you can see the schema exactly as it leaves the hotel:

| In the class | In the schema sent | What it means for the model |
|---|---|---|
| `intent: Literal["booking", ..., "other"]` | `"enum": ["booking", ..., "other"]` | one of the hotel's five intents, and nothing else |
| `urgent: bool` | `"type": "boolean"` | `true` or `false`, not the text `"yes"` |
| `room_number: str \| None`, with no default | `"anyOf": [{"type": "string"}, {"type": "null"}]`, and listed in `required` | a room as text, or `null`; never left out |
| every field | `"required": ["intent", "urgent", "room_number"]` | all three, every time |
| any class | `"additionalProperties": false` | no field the class does not have |
| the class's docstring | `"description"` | the docstring is sent to the provider |

The last line is easy to miss: the docstring of the class goes to the provider with every request, as the schema's description. Write it for the model, and keep notes for people in comments, as `main.py` does.

**What the SDK changes on the way.** Before it sends the schema, anthropic 2.25.0 runs it through `transform_schema` (`lib/_parse/_transform.py`, checked in `tests/test_sdks.py`). Three of its rules shape how you write the class:

- **Every object gets `"additionalProperties": false`**, whatever the class says about extra fields.
- **`required` comes from the class.** A field with a default, such as `room_number: str | None = None`, is not required, so the model may leave it out, and Pydantic quietly fills in `None`. Step 2.2 shows that OpenAI's SDK makes the same field required, so one class would send two different schemas. The rule this course keeps: every field is required, and "no value" is written as `| None` with no default.
- **Keywords the SDK treats as unsupported move into the description.** A default, a minimum, a maximum length or a pattern is removed from the field and added to its description as text, "so that the model *might* follow them", in the words of the SDK's own comment. The API does not enforce them; only your validation does. Step 2.4 builds on this.

**Why the class still forbids extra fields.** The schema already says `additionalProperties: false`. The class says it again (`extra="forbid"`), and refuses text where JSON wants a boolean (`strict=True`), so that it refuses what the schema refuses. With Pydantic's default, an extra field is dropped without a word, and with `extra="allow"` it is kept. A reply can break the schema when it comes from an endpoint that does not enforce it, such as a gateway or a local model (Module 7 checks what Ollama's compatible endpoints do), or from a recording. Four of `recorded.json`'s replies break it on purpose, and each goes to a person.

**What `parse` does with the reply.** `messages.parse` returns a `ParsedMessage`: the same `Message` as step 1.1, whose text blocks also carry a `parsed_output`. Before it returns, the SDK validates the text of every text block against the class, whatever the `stop_reason` (`lib/_parse/_response.py`). Two things follow:

- A reply whose text does not fit, because it was cut off at `max_tokens`, or is a refusal written in words, or breaks the schema, raises Pydantic's `ValidationError` from inside `parse`. Your code never sees the reply, or its `stop_reason`. Here `triage` catches the error and sends the message to a person; step 2.3 reads the `stop_reason` before it validates, so the reason says what really happened.
- A reply that does fit is still not an answer unless it finished. A reply that stopped for `tool_use` can hold text that parses. `read_triage` reads `stop_reason` first, as step 1.1's `to_reply` does.

**A triage sorts; it never decides.** `Triage` tells the front desk what a message is about. It never decides that a message is safe to answer: in the capstone, step 8.2 will run the hand-over rules in plain code before any call and again on the draft, and the model's triage will be able to add a hand-over but never remove one.

## Check questions

```question
id: default-not-required
prompt: Triage has room_number with the type str | None and the default None. What does the Anthropic SDK send for it?
options:
  - room_number in required, with a type of string or null
  - room_number left out of required, and its default written into its description
  - Nothing at all, because a field with a default is not sent
answer: room_number left out of required, and its default written into its description
explanation: >-
  The SDK takes required from the class, and a field with a default is not required. It treats the default as a keyword
  the API does not support and moves it into the description. The model may then leave the room out, and Pydantic fills
  in None without a word. With no default, the field is required and may still be null.
```

```question
id: why-forbid
prompt: The SDK sends additionalProperties false whatever the class says. Why does Triage still set extra="forbid"?
options:
  - Because the SDK refuses a class without it
  - So that the class refuses what the schema refuses, including a reply from an endpoint that does not enforce it
  - Because forbid makes the schema shorter
answer: So that the class refuses what the schema refuses, including a reply from an endpoint that does not enforce it
explanation: >-
  The schema is what we ask the provider for; the class is the check on our side. With Pydantic's default an extra field is
  dropped silently, and with extra="allow" it is kept. A gateway, a local model or a recording can send a reply that
  breaks the schema, and the class is what catches it.
```

```question
id: parse-raises
prompt: A reply is cut off at max_tokens in the middle of its JSON. What does messages.parse do?
options:
  - It returns the message, with parsed_output set to None
  - It raises Pydantic's ValidationError before it returns, so the stop_reason is never seen
  - It sends the request again with a higher limit
answer: It raises Pydantic's ValidationError before it returns, so the stop_reason is never seen
explanation: >-
  The SDK validates the text of every text block against the class, whatever the stop_reason. Half a JSON object does
  not validate, so parse raises. Step 2.3 reads the stop_reason before validating, so the reason is the real one.
```

```question
id: docstring-sent
prompt: Where does the docstring of the Triage class end up?
options:
  - Only in the code, for people who read it
  - In the schema's description, sent to the provider with every request
  - In the system prompt, in place of SYSTEM
answer: In the schema's description, sent to the provider with every request
explanation: >-
  Pydantic puts a model's docstring into its JSON schema as the description, and the SDK sends the schema. Write the
  docstring for the model, and keep notes for people in comments.
```

```question
id: tool-use-parses
prompt: In your own words, why does read_triage check stop_reason even though the text has already passed validation?
answer: >-
  Text that fits the schema is not an answer unless the model finished. A reply that stopped for a tool, a pause or a
  refusal can still hold text that parses, and it is a step on the way, not the triage.
explanation: >-
  Step 1.1's rule holds with a schema too: finished only on end_turn. A schema shapes the text; stop_reason says
  whether the text is the answer.
```

## Hands-on

`main.py` holds the hotel's settings, tonight's messages, `ForAPerson` and `recorded_client`. Read `test_main.py` first, then write four things:

- the fields and `model_config` of `Triage`, as the comments in the class say;
- `ask_for_triage(client, text)`, one call to `messages.parse` with `output_format=Triage`;
- `read_triage(message)`, which reads `stop_reason` first and then `parsed_output`;
- `triage(client, text)`, which catches the `ValidationError` that `parse` raises and sends the message to a person.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/20   # this step's folder: 20 is step 2.1
python main.py
```

It sorts tonight's four messages and prints the schema that left the hotel with each request.

## Recap and next

One Pydantic class is both the schema the request sends and the check on the reply: every field required, `| None` instead of a default, extra fields forbidden, and nothing converted on the way in. `parse` validates before it returns, so a reply that does not fit raises, and its `stop_reason` is lost. **Next:** step 2.2 sends the same class through OpenAI's Responses API, whose SDK changes a schema in other ways.
