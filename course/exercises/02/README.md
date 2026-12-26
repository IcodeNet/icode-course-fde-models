# One call to a model meets real replies

## Concept

Step 0.1 sets the goal: code around a model call that a customer's team can trust. This step shows why that code is needed. The Acme Riverside Hotel receives guest messages all evening, by email and through its website, and the front desk wants each one sorted: what it is about, and whether it is urgent. A first script asks a model to sort each message and reads its JSON answer. It works on the reply it was written for. Tonight's other four replies break it, and one of them never reaches the model at all.

The model here is played by **recorded replies**: `recorded.json` holds five answers in the exact shape the Messages API sends, and `recorded_client` replays them through `httpx2.MockTransport`, so nothing leaves your computer. Each is a reply a real model or a real service can send. [Step 3.2 of course 1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/32/README.md) builds the same kind of fake with `httpx.MockTransport`. The SDKs in this course are built on [httpx2](https://github.com/pydantic/httpx2), which describes itself as a continuation of httpx and is maintained by the Pydantic team. It has the same `Client` and `MockTransport` that course 1 uses, so the fake comes from `httpx2`. The Anthropic SDK refuses an `httpx` client, and a mocking library that patches `httpx`, such as RESPX, never sees the SDKs' requests.

## Theory

**The first script.** `ask` sends one message to the Messages API: the model's name, `max_tokens`, a system prompt that asks for JSON only, and the guest's message. `first_script` takes the text of the first content block and parses it:

```python
reply = ask(client, text)
return dict(json.loads(reply.content[0].text))
```

**Tonight's replies, and what they do to it.**

| Message | The reply | The first script |
|---|---|---|
| "Can I park my car at the hotel on Friday night?" | `{"intent": "parking", "urgent": false}` | Works |
| "What time does breakfast start on Sunday?" | A friendly sentence, then the JSON inside a code fence | Crashes: `JSONDecodeError` |
| "The heating in room 214 has been off since 6pm..." | An explanation that stops at 60 tokens, with `stop_reason` set to `max_tokens` | Crashes: `JSONDecodeError`, on the most urgent message of the night |
| "Is the spa open late?" | `{"intent": "spa", "urgent": "no"}` | Accepts an intent the hotel does not have, and the text `"no"` as an urgency |
| "I'd like to add a night to my booking, please." | HTTP status 529, `overloaded_error`: the service is busy | Crashes: `anthropic.OverloadedError` |

Three things in that table are easy to miss:

- **`stop_reason` says why the model stopped.** `end_turn` means it finished. `max_tokens` means it hit your limit, wherever it was; `refusal` and `stop_sequence` are other reasons. A reply that did not finish is never an answer, however much of it parses.
- **Asking for JSON in the prompt is a request, not a guarantee.** A model can wrap the JSON in words, or choose a value that is not on the list. Module 2 makes the API itself keep to a schema. Even then the reply is data from outside your program, so it is validated, as [Module 2 of course 1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/20/README.md) teaches.
- **The SDK retries before it tells you.** With its default settings the Anthropic SDK tries a call 3 times (its `DEFAULT_MAX_RETRIES` is 2, after the first) before it raises `OverloadedError`. A test in this step counts the requests. That can be right, and it also means a second layer of retries in your code multiplies the calls. `recorded_client` passes `max_retries=0`, so each recorded reply is used once; Module 5 decides who retries, how often and within what deadline.

**The safe version.** Two functions, the same rule as course 1's step 0.2: never guess, never stop the batch, always say why.

- `read_reply(message)` reads a reply. A reply that did not finish, text that is not JSON, or JSON that is not a `Triage` (an intent from the list, and a real `true` or `false` for urgent) becomes `ForAPerson` with a plain reason. Do not dig the JSON out of the words or the code fence: a reply that needs repairing is a reply that may be wrong. `Triage` is a Pydantic model with `extra="forbid"` and `strict=True`, so an extra field is refused and the text `"yes"` is not read as true. A reason names a wrong `Triage` field by its name, and a field `Triage` does not have only as "an unknown field": the reply chooses that name, and it can hold the guest's words.
- `triage(client, text)` makes the call and catches the SDK's errors: an error status from the service (`anthropic.APIStatusError`, with its `status_code`) and a service that cannot be reached or does not answer in time (`anthropic.APIConnectionError`, of which a timeout is one kind).

A reason never repeats the guest's message. Messages hold names, rooms and card numbers, and reasons go into logs and onto screens; a test checks it.

## Check questions

```question
id: stop-reason
prompt: A reply's stop_reason is "max_tokens" and its text happens to be valid JSON. What should the code do?
options:
  - Use it, because it parses
  - Treat it as unfinished, because the model stopped at our limit and the JSON may be missing what came next
  - Retry with the same max_tokens
answer: Treat it as unfinished, because the model stopped at our limit and the JSON may be missing what came next
explanation: >-
  The limit cut the model off wherever it was. A shorter JSON object can parse and still lack a field, or the model may
  have meant to say more. A retry with the same limit is likely to stop in the same place. Module 6 sets limits on
  purpose, and Module 2 keeps replies short by asking for a schema.
```

```question
id: sdk-retries
prompt: With the Anthropic SDK's default settings, how many requests does one call to an overloaded service send before it raises?
options:
  - "1"
  - "2"
  - "3"
answer: "3"
explanation: >-
  The first request and two retries: DEFAULT_MAX_RETRIES is 2. The test test_by_default_the_sdk_sends_an_overloaded_call_three_times
  counts them. If your own code also retries 3 times, one guest message can become 9 requests.
```

```question
id: why-not-repair
prompt: Why does read_reply send a reply with words around the JSON to a person, instead of cutting the JSON out?
options:
  - Cutting it out is too slow
  - A reply that did not follow the instruction may be wrong in other ways too, and guessing hides the problem
  - Python cannot find text inside a code fence
answer: A reply that did not follow the instruction may be wrong in other ways too, and guessing hides the problem
explanation: >-
  Repairs pile up: one for code fences, one for a trailing comma, one for single quotes, and each can turn a wrong reply
  into a plausible one. Module 2 fixes the cause, with structured output, and keeps the validation.
```

```question
id: reason-privacy
prompt: In your own words, why must a reason never include the guest's message?
answer: >-
  Reasons are shown on screens and written into logs, which more people can read and which are kept longer. A guest's
  message can hold a name, a room number or card details, so copying it into a reason spreads personal data.
explanation: >-
  The reason only has to say what went wrong with the reply. Staff read the message itself where it belongs, in the
  hotel's inbox.
```

## Hands-on

`main.py` holds tonight's messages (`TONIGHT`), `recorded_client`, `ask` and `first_script`. The first tests pass from the start: they show the four surprises, and that the SDK sends an overloaded call three times. Write two functions, and read `test_main.py` first:

- `read_reply(message)` returns a `Triage`, or a `ForAPerson` with one of the reasons in its docstring.
- `triage(client, text)` calls `ask`, turns the SDK's errors into a `ForAPerson`, and passes a reply to `read_reply`.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/02   # this step's folder: 02 is step 0.2
python main.py
```

It sorts the five messages: one triage and four messages for a person, each with its reason, from five requests, none of them over the network.

## Recap and next

You have seen a model call fail in four ways that no one sees in a demo, and you send every unclear reply to a person with a reason, without losing the night's other messages. **Next:** the recap of Module 0. Then Module 1 makes real requests with both SDKs, and records real replies for tests like these.
