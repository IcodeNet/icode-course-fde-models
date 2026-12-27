# The same with the Responses API

## Concept

Step 2.1 sends a Pydantic class as a schema with the Anthropic SDK, and finds that the SDK changes a schema on the way: it closes every object to extra fields, and moves what it treats as unsupported into the description. It leaves a question open: would the same class mean the same thing to another provider? This step sends step 2.1's `Triage` through OpenAI's Responses API, with the OpenAI SDK's `responses.parse`. The SDK sends it as a **strict** schema, and changes it in other ways. A class written by step 2.1's rules comes through unchanged; a class with a default does not. You write a check that refuses such a class before it is ever sent.

## Theory

**The request.** `client.responses.parse(..., text_format=Triage)` sends the same request as step 1.2, plus the schema in `text.format`:

| Field in `text.format` | Value | Where it comes from |
|---|---|---|
| `type` | `"json_schema"` | the SDK |
| `name` | `"Triage"` | the class's name |
| `strict` | `true` | the SDK, always, for a `text_format` (`lib/_parsing/_responses.py`) |
| `schema` | the class's JSON schema, made strict | the SDK's `to_strict_json_schema` (`lib/_pydantic.py`) |

`store=False` is sent on purpose, as in step 1.2: left out, it means `true`, and a triage has no reason to be kept on the provider's side.

**What "strict" changes.** OpenAI's SDK (openai 3.76.1) makes the class's schema strict with three rules, each tested in this step and in `tests/test_sdks.py`:

| The class has | Anthropic's SDK sends (step 2.1) | OpenAI's SDK sends |
|---|---|---|
| a field with a default of `None` | not required; `{default: None}` in the description | required, may be `null`; the default removed |
| a field with another default, such as `nights: int = 1` | not required; `{default: 1}` in the description | required, and `"default": 1` kept in the schema |
| Pydantic's default for extra fields (`ignore`) | `additionalProperties: false` | `additionalProperties: false`, added because the class says nothing |
| `extra="allow"` | `additionalProperties: false` | `additionalProperties: true`, kept, with `strict: true` |
| every field required, no defaults, `extra="forbid"` | the class's schema, unchanged in meaning | the class's schema, exactly (`Triage.model_json_schema()`) |

So the same class with `note: str | None = None` is a field the model may leave out for Anthropic, and a field it must always send for OpenAI. Whether OpenAI's API accepts a kept default or `additionalProperties: true` in a strict schema is OpenAI's own rule, in its [structured outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs); this course does not rely on it. It writes the class so that neither SDK has anything to change: the last line of the table.

**A check that refuses a class.** `strict_problems(model)` lists what a class says that a strict schema cannot keep: extra fields not refused, and each field with a default (Pydantic's `field.is_required()` is false for a default and for a `default_factory`). An empty list means the schema sent says what the class says. A team runs a check like this as a test over every class it sends as a schema, so a field with a default never reaches a provider by accident. `Triage` passes it.

**Reading the reply, status first.** `responses.parse` returns a `ParsedResponse`: step 1.2's `Response`, whose `output_text` parts also carry a `parsed` value, and an `output_parsed` property that returns the first of them. It is `None` when there is nothing to parse:

- **A refusal.** A refusal is a `refusal` part, not `output_text`, so there is nothing to parse (`types/responses/parsed_response.py`).
- **No final answer.** A completed response whose output holds only a reasoning item, or a message whose `phase` is not `final_answer`, has no parsed value (`lib/_parsing/_responses.py`).

Reading `output_parsed.intent` without checking for `None` raises `AttributeError` on exactly the messages a person should read. `read_triage` checks, in order: the `status` (an `incomplete` reply names its reason, such as `max_output_tokens` or `content_filter`, from `incomplete_details`), a refusal, and then `output_parsed`.

**`parse` still raises first.** As in step 2.1, the SDK validates the text of every `output_text` part of a final answer before it returns, whatever the status: a message whose `phase` is missing or `final_answer`. A reply cut off at `max_output_tokens` in the middle of its JSON raises `ValidationError` from inside `parse`, and `triage` sends it to a person as "the reply is not a triage". An incomplete reply whose text happens to parse, such as one stopped by the content filter after the JSON was complete, does reach `read_triage`, and its status keeps it from being read as an answer. Step 2.3 reads the status before it validates, for both providers.

## Check questions

```question
id: none-default-openai
prompt: A class has note with the type str | None and the default None. What does the OpenAI SDK send for it in a strict schema?
options:
  - note left out of required, as Anthropic's SDK does
  - note in required, with a type of string or null, and the default removed
  - Nothing at all, because a strict schema cannot hold a null
answer: note in required, with a type of string or null, and the default removed
explanation: >-
  The OpenAI SDK lists every property as required and removes a default of None, so the model must always send note,
  as a string or as null. The same class sends a different schema to Anthropic, which is why the course writes no
  defaults at all.
```

```question
id: output-parsed-none
prompt: When is output_parsed None in a ParsedResponse?
options:
  - Only when the request did not pass a text_format
  - When the reply holds a refusal part or no final answer to parse, for example
  - Never, because the SDK raises instead
answer: When the reply holds a refusal part or no final answer to parse, for example
explanation: >-
  A refusal is a refusal part, not output_text, so nothing is parsed; a reasoning item or a commentary message is not
  parsed either. Code that reads output_parsed.intent without checking crashes on exactly the replies a person should
  read.
```

```question
id: allow-extras-openai
prompt: A class sets extra="allow". What does the OpenAI SDK put in the strict schema's additionalProperties?
options:
  - false, as for every strict schema
  - true, kept from the class's own schema
  - Nothing, because the field is removed
answer: true, kept from the class's own schema
explanation: >-
  The SDK adds additionalProperties false only when the class's schema says nothing about extra fields. A class that
  allows them says true, and the SDK keeps it. strict_problems refuses such a class before it is sent.
```

```question
id: status-before-parsed
prompt: A response has status "incomplete", with the reason content_filter, and its text is a complete, valid triage. What does read_triage return?
options:
  - The Triage, because its text validated
  - A ForAPerson, because an incomplete reply is not an answer
  - An error, because an incomplete reply cannot be parsed
answer: A ForAPerson, because an incomplete reply is not an answer
explanation: >-
  The status comes first, and the reason names it: the reply is incomplete, content_filter. An incomplete reply is not
  an answer even when its text happens to parse; step 1.2 kept the same rule for output_text.
```

```question
id: strict-check-why
prompt: In your own words, why write strict_problems as a test over the classes you send, instead of reading each schema by eye?
answer: >-
  Because the SDK changes a schema quietly: a default or an open class goes out as something the class did not say,
  and nothing fails. A test that refuses those classes catches the change before any request is sent.
explanation: >-
  A check in code runs on every change and every new class. Reading schemas by eye is how a field with a default
  reaches a provider by accident.
```

## Hands-on

`main.py` holds the settings, step 2.1's `Triage` (given), `ForAPerson`, `recorded_client` and `sent_schema`, which shows the strict schema the SDK sends for any class without any network. Read `test_main.py` first, then write four functions:

- `ask_for_triage(client, text)`, one call to `responses.parse` with `text_format=Triage` and `store=False`;
- `read_triage(response)`, the status first, then a refusal, then `output_parsed`;
- `triage(client, text)`, which catches the `ValidationError` that `parse` raises;
- `strict_problems(model)`, the check that refuses a class a strict schema cannot keep.

Press **Run tests**. Red at the start is normal. Three tests pass from the start: they show what the SDK sends for a class with a default, and for a class open to extra fields, through the given `sent_schema`.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/22   # this step's folder: 22 is step 2.2
python main.py
```

## Recap and next

The same class goes to OpenAI as a strict schema, unchanged, because it has no defaults and refuses extra fields; `strict_problems` refuses a class that would be changed. `output_parsed` is read only after the status and a refusal, and is `None`-checked. Both SDKs' `parse` raise on text that does not fit, before the stop reason or the status can be read. **Next:** step 2.3 reads them first, for both providers, and gives a reply that breaks the schema one repair, then a person.
