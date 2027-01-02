# Recap: what we learned

Module 2 puts the shape of the answer in the request: one Pydantic class becomes the schema each SDK sends and the check on what comes back, the code reads why a reply ended before it trusts the text, a reply that broke the schema gets one repair and no more, and the hotel's own facts check what no schema can. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 2.1 · A schema from a Pydantic class, with the Anthropic SDK

- **The problem.** Asking for JSON in the prompt is only a request: step 0.2's replies wrapped it in words and chose values the hotel does not have.
- **Our approach.** `messages.parse(output_format=Triage)` sends the class as a JSON schema in `output_config.format`. The class is written so the schema says what it means: every field required, "no value" as `| None` with no default, extra fields forbidden, nothing converted on the way in. The docstring goes to the provider as the description, so notes for people go in comments. `parse` validates before it returns, so a reply that does not fit raises `ValidationError`.
- **In production?** Yes. Teams keep the classes they send as schemas in one place, review a change to one like a change to an API, and test the schema each SDK sends, because the SDK changes it on the way.

### 2.2 · The same with the Responses API

- **The problem.** The same class meant something different to another SDK: OpenAI's makes every field required, keeps a default that is not `None`, and keeps a class open to extra fields open.
- **Our approach.** `responses.parse(text_format=Triage)` with `store=False`; `Triage` goes through unchanged because it has nothing for a strict schema to change, and `strict_problems` refuses a class that has. `output_parsed` is read after the status and a refusal, and checked for `None`.
- **In production?** Yes: a test that runs a check like `strict_problems` over every schema class, so a field with a default never reaches a provider by accident. Module 7 puts both providers behind one interface of our own, and the same class serves both.

### 2.3 · When the shape still fails

- **The problem.** With both SDKs, a reply cut off in its JSON, or one that broke the schema, raises `ValidationError` inside `parse`, and so does an Anthropic refusal written in words; an OpenAI refusal returns normally with `output_parsed` set to `None`, and only an explicit check tells it from a reply with no answer. Nothing says which failure is worth one more request.
- **Our approach.** `create` with the same schema, the stop reason or the status read first, and then the text validated. A finished reply that broke the schema, or a `schema_enforcement_failed`, gets one repair with the reason; a refusal, `max_tokens`, `pause_turn` and an incomplete response go to a person at once; no message costs more than two requests.
- **In production?** Yes, with numbers: teams count repairs and hand-overs per reason, so a prompt or schema change that doubles the repairs shows up before the bill does (Module 5's log line, Module 6's ledger).

### 2.4 · Rules the schema cannot hold

- **The problem.** A reply can keep to the schema and still name a room the hotel does not have, or a date that has gone. Even a minimum or a pattern in the schema reaches the model only as a description.
- **Our approach.** Pydantic validators that take the hotel's facts (its rooms and today's date) as the validation context, refuse a value they cannot check, and never take a fact from the reply or the computer's clock. Validation with the facts happens after `create`, because `parse` passes no context.
- **In production?** Yes. The facts come from the hotel's own systems at the time of the call, and a value that fails goes to a person rather than to the nearest guess. Which of the guest's own bookings a room or a date belongs to is Module 3's question, asked through a tool.

## Check questions

```question
id: recap-one-class
prompt: Why does the course write one Pydantic class with every field required and no defaults, for both providers?
options:
  - Because Pydantic cannot write a default into a schema
  - So that both SDKs send a schema that says what the class says, and the class checks the reply by the same rules
  - Because optional fields cost more tokens
answer: So that both SDKs send a schema that says what the class says, and the class checks the reply by the same rules
explanation: >-
  Anthropic's SDK leaves a field with a default out of required; OpenAI's makes it required. With no defaults, neither
  SDK has anything to change, and the class refuses what the schema refuses.
```

```question
id: recap-repair
prompt: Which reply gets one repair?
options:
  - A refusal
  - A reply cut off at max_tokens
  - A finished reply whose text breaks the schema
answer: A finished reply whose text breaks the schema
explanation: >-
  The model finished and the reply does not fit, so one more request with the reason may give one that does. A refusal
  is not a mistake to correct, and a cut-off reply meets the same limit again.
```

```question
id: recap-facts
prompt: In your own words, where do a validator's facts come from, and why?
answer: >-
  From the hotel's own code, passed in as the validation context: its list of rooms and today's date where the hotel
  is. Never from the reply, which is what is being checked, and never from the computer's clock, which can be in
  another time zone and makes tests change from day to day.
explanation: >-
  A check is only as good as what it checks against. Facts passed in are decided in one place, and a validator that
  has none refuses the value instead of passing it.
```

## Further reading

- [Anthropic structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs): `output_config.format` and the reply that does not keep to it
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs): strict schemas and the keywords they support
- [Anthropic SDK for Python](https://github.com/anthropics/anthropic-sdk-python): `messages.parse` and `transform_schema`
- [OpenAI SDK for Python](https://github.com/openai/openai-python): `responses.parse` and the strict schema it sends
- [Pydantic validators](https://pydantic.dev/docs/validation/latest/concepts/validators/): field validators and the validation context
- [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course): structured output through a framework, later on the path

**Next:** Module 3 lets the model ask the hotel's systems for the facts it does not have, through tools, and keeps every decision about what may run in our code.
