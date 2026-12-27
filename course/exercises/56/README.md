# A fallback model or provider

## Concept

Step 5.4 ends an answer with `DeadlineExceeded`, and step 5.2 gives up after three attempts at an overloaded service. Both send the message to a person. Often there is a better second choice: a smaller, faster model from the same provider, or the same kind of model from the other provider. This step asks that **fallback** when, and only when, the first choice failed for a reason the fallback does not share, and says in the answer which model wrote it.

## Theory

**When a fallback helps.** A fallback is a second request to a different model. It helps only when the first failure was about that model or provider, not about the request:

| The first model's error | Fall back? | Why |
|---|---|---|
| 529 Overloaded (`anthropic.OverloadedError`) | yes | that service is busy; another may not be |
| `DeadlineExceeded` (step 5.4) | yes | a smaller or less busy model may answer in what is left |
| 400 Bad Request | no | the same request is wrong for any model |
| 401 Unauthorized, 403 Forbidden | no | a key problem; the fallback's key is a setting a person checks |
| 429 Too Many Requests | no | the hotel's own limit (step 5.3), not the model's trouble |
| anything else | no | the message goes to a person, with the error's class |

A fallback on 400 is the mistake to watch: the second request fails the same way, after a second wait, and the error the person sees is the fallback's, not the first. In anthropic 2.25.0, `OverloadedError` is a kind of `InternalServerError` (`tests/test_sdks.py`), so `falls_back` names it exactly instead of every server error.

**Chosen in settings.** Which provider and model answer first, and which answer second, are settings, read with [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) from environment variables that start with `ACME_DESK_`, as course 1's [step 2.3](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/24/README.md) teaches. The hotel can move its fallback to the other provider by changing `ACME_DESK_FALLBACK_PROVIDER`, without changing code. The settings hold no key: each client is made with its own, as in Module 1. The defaults here are Anthropic's `claude-sonnet-5-6` first and `claude-haiku-5-5` second, names from the pinned SDK's model list; which models suit a hotel, and their prices, are for the providers' own pages.

**The answer says who wrote it.** `Answer` carries the text, the provider and the model. The front desk sees which model drafted a reply, and step 5.6's log line records it, so a week of drafts from the fallback shows up in numbers, not by accident.

**Each model is asked once.** `answer` asks the primary, then, if it may, the fallback, and stops. If the fallback fails too, the message goes to a person. Each "ask" here is one request; in the hotel's service each one would be step 5.4's retries inside one deadline, and the fallback gets what is left of it.

## Check questions

```question
id: fallback-400
prompt: The primary model answers 400 Bad Request. What does answer do?
options:
  - Asks the fallback, in case it accepts the request
  - Hands the message to a person, and never asks the fallback
  - Retries the primary three times
answer: Hands the message to a person, and never asks the fallback
explanation: >-
  A bad request is wrong for any model, so the fallback would fail the same way, after another wait.
```

```question
id: fallback-529
prompt: The primary is overloaded (529), and the settings name OpenAI's gpt-6.2-sol as the fallback. What does the answer say?
options:
  - It says nothing about who wrote it
  - It says the provider is openai and the model is gpt-6.2-sol
  - It says the primary wrote it, because it was asked first
answer: It says the provider is openai and the model is gpt-6.2-sol
explanation: >-
  The answer names the model that wrote it, so the front desk and the log line can tell a fallback draft from a
  primary one.
```

```question
id: settings-env
prompt: How does the hotel move its fallback to the other provider?
options:
  - By changing the code of falls_back
  - By setting ACME_DESK_FALLBACK_PROVIDER and ACME_DESK_FALLBACK_MODEL in its environment
  - By sending the API key in the request
answer: By setting ACME_DESK_FALLBACK_PROVIDER and ACME_DESK_FALLBACK_MODEL in its environment
explanation: >-
  pydantic-settings reads the fields from environment variables with the prefix. A change of provider is a change of
  setting, not of code.
```

```question
id: rate-limit-no-fallback
prompt: Why is a 429 not a reason to fall back here?
options:
  - Because a 429 never happens
  - Because it is a limit on the hotel's own account, which step 5.3 paces, not a sign that the model is in trouble
  - Because the fallback has no rate limit
answer: Because it is a limit on the hotel's own account, which step 5.3 paces, not a sign that the model is in trouble
explanation: >-
  Moving to another model to get round the hotel's own limit hides the problem the limit is reporting.
```

```question
id: both-fail
prompt: In your own words, what happens when the primary is overloaded and the fallback fails too, and why not try a third?
answer: >-
  The message goes to a person, with the fallback's error class. A third model would mean another wait for the guest,
  and two failures in a row is a sign to stop and let a person answer.
explanation: >-
  A fallback is one second choice, not a search for any model that answers. The deadline and the person are the limit.
```

## Hands-on

`main.py` holds `Settings`, `Answer`, `ForAPerson`, `DeadlineExceeded` and the two recorded askers, `ask(model, text)` for each provider. Read `test_main.py` first, then write two functions:

- `falls_back(error)`, only an overload or a deadline;
- `answer(settings, askers, text)`, the primary, then the fallback when it may, and an answer that says who wrote it.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/56   # this step's folder: 56 is step 5.5
python main.py
```

## Recap and next

A fallback is asked only when the first model is overloaded or the deadline ran out, never on an error it would meet too; the models are settings; and the answer says which one wrote it. **Next:** step 5.6 writes one log line for every model call, with the facts a team needs and none of the guest's words.
