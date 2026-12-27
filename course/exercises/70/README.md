# An interface of our own

## Concept

Every step so far has written each idea twice, once per SDK: the Messages API and the Responses API, two error hierarchies, two ways for a reply to end. The hotel's own code, the part that decides what the front desk sees, has had to know which provider it is talking to. Changing provider then means changing that code everywhere. This module puts **one interface of the hotel's own** in front of the providers, so that the rest of the code names neither SDK, and a setting chooses the provider.

## Theory

**An interface in the hotel's words.** `DeskModel` is a Python `Protocol`: a list of what the front desk needs, with no code of its own. It has three methods, `triage(text)`, `draft(text)` and `stream(text)`, and they return the hotel's own types: step 2.1's `Triage`, a `Draft` (the text, and which provider and model wrote it), and plain strings. Any class with those methods is a `DeskModel`; nothing has to inherit from it, so the type checker checks the fit and the code stays free of a shared base class. This is structural typing, from [PEP 544](https://peps.python.org/pep-0544/); here it draws the line between the hotel and the SDKs.

**An adapter per provider.** `AnthropicDesk` and `OpenAIDesk` are **adapters**: each turns the interface into one SDK's calls, and turns the SDK's replies back into the hotel's types. Each one holds what earlier modules taught about its provider: for the triage, Triage's schema sent as step 2.1's `messages.parse` sends it, and step 2.2's `responses.parse`; `stop_reason` and `status` for whether a reply is whole (step 2.3); and the stream readers of Module 4. On the Anthropic side the schema goes through `messages.create`, with `output_config` and `anthropic.transform_schema(Triage)`, so that `stop_reason` is read before the text. None of that is new here; what is new is where it lives. Outside the adapter, no `Message`, no `Response`, no `ParsedResponse` and no SDK error is ever seen.

**One error of our own.** An SDK error that leaves an adapter makes the caller import that SDK to catch it, and then the caller knows the provider again. So every failure becomes `DeskError`, with a `kind` that says what a person or the code can do about it:

| `kind` | From | What helps |
|---|---|---|
| `unavailable` | a connection error; a status of 408, 409, 429 or 500 or more (step 5.2's rule); inside a stream, an Anthropic error event of a busy or failed service, or an OpenAI `response.failed` with `server_error` or `rate_limit_exceeded` | another try, or another model (Module 5) |
| `rejected` | any other status: a bad request, a wrong key | nothing at run time: a person fixes the request or the key |
| `refused` | Anthropic's `stop_reason` `refusal`, or a `refusal` part in a Response | a person answers |
| `bad_reply` | a reply cut off, not completed, or that does not fit `Triage` | a person answers, or one repair (step 2.3) |

`mapped_errors` does the turning, as a context manager around each call, and keeps the original error as the `__cause__`, so a log line (step 5.6) still has it.

**The provider is a setting.** `Settings` reads `ACME_DESK_PROVIDER` and `ACME_DESK_MODEL`, as step 5.5's fallback does, and `make_desk` builds the matching adapter. The rest of the hotel's code is handed a `DeskModel`. A third provider is a new adapter and a new value of the setting, with no change anywhere else. Step 7.2 checks that every adapter behaves the same, and steps 7.3 and 7.4 add two more.

## Check questions

```question
id: why-own-error
prompt: Why does an adapter raise DeskError instead of letting anthropic.OverloadedError through?
options:
  - Because DeskError is faster
  - Because a caller that catches an SDK error has to import that SDK, and then it knows the provider again
  - Because the SDK errors cannot be caught
answer: Because a caller that catches an SDK error has to import that SDK, and then it knows the provider again
explanation: >-
  The interface is only provider-free if both what comes out and what is raised are the hotel's own. The SDK error
  stays attached as the cause, for the log.
```

```question
id: protocol
prompt: What does an adapter need, to count as a DeskModel?
options:
  - To inherit from DeskModel
  - The methods and attributes the Protocol lists, with matching types
  - To be registered in the settings
answer: The methods and attributes the Protocol lists, with matching types
explanation: >-
  A Protocol is checked by shape. The adapters share no base class; the type checker compares each one with the
  list.
```

```question
id: kind-429
prompt: A provider answers 429. Which kind of DeskError does the adapter raise?
options:
  - rejected
  - unavailable
  - refused
answer: unavailable
explanation: >-
  Step 5.2's rule, in the interface's words: a rate limit can pass, so another try or another model may help. A 401
  cannot pass, and is rejected.
```

```question
id: new-provider
prompt: The hotel adds a third provider. What changes?
options:
  - Every function that calls a model
  - A new adapter, and a new value the setting can take
  - The Triage class
answer: A new adapter, and a new value the setting can take
explanation: >-
  The rest of the code is handed a DeskModel. Steps 7.3 and 7.4 do exactly this, twice.
```

## Hands-on

`main.py` holds `Triage`, `Draft`, `DeskError`, the `DeskModel` interface, `Settings`, the recorded clients, `mapped_errors`, the two `stream` methods and the checks of steps 2.2 and 2.3 (`check_stop`, `check_response`). Read `test_main.py` first, then write five functions:

- `AnthropicDesk.triage` and `AnthropicDesk.draft`;
- `OpenAIDesk.triage` and `OpenAIDesk.draft`;
- `make_desk(settings, anthropic_client, openai_client)`.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/70   # this step's folder: 70 is step 7.1
python main.py
```

It sorts a message and drafts a reply with each provider, through the same interface.

## Recap and next

One interface in the hotel's words, an adapter per provider that turns SDK calls, replies and errors into the hotel's own types, and the provider chosen in settings. **Next:** step 7.2 checks that every adapter keeps the same promises, with one set of tests run against each.
