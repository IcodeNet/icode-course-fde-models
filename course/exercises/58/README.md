# One log line per model call

## Concept

Steps 5.1 to 5.5 make decisions in code: retry, wait, stop, fall back. Each decision is invisible unless it is written down. When a guest's draft took 40 seconds last Tuesday, someone has to find out why: which model, how many retries, which request the provider can look up. Course 1's [step 5.5](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/58/README.md) builds structured logs for a service; this step writes **one log line for every model call**, with the facts a team needs and none of the guest's words. Step 3.3 keeps an exception's own message away from the model and sends it to the hotel's own log; this step shows the pattern for model calls: the error's class, its status and its fixed error code, never its message. Logging tool failures the same way is left to the team, or to the capstone.

## Theory

**Structured, one line per call.** [structlog](https://www.structlog.org/en/stable/) writes each log line as an event name and named fields, not a sentence, so a team can count and search them ("every call with retries above 1 last week"). The line is written once per call, after the last attempt, however many attempts there were. A line per attempt would make every retry look like a separate call, and a dashboard would count three calls where the guest waited for one.

**The fields.** `call_fields` builds them, and nothing else goes in:

| Field | What it holds | Where it comes from |
|---|---|---|
| `provider`, `model` | who was asked | the settings (step 5.5 adds the fallback's) |
| `request_id` | the provider's id for the last request | `message._request_id` (step 1.1), or the error's `request_id` |
| `input_tokens`, `output_tokens`, `cached_tokens` | what the call is charged in | `usage`, with the cache counts in the input, as in step 1.1 |
| `latency_ms` | how long the guest waited for this call, waits included, in whole milliseconds | the clock, before the first attempt and after the last |
| `retries` | attempts after the first | counted in the code, as tenacity runs them |
| `outcome` | `ok` or `error` | |
| `error`, `status_code`, `error_code` | for a failure: the error's class, its HTTP status, and the `type` code in the error's body, such as `overloaded_error`, kept only when the SDK names it and `other` otherwise (None when the error is not an error status) | the exception, and `error_code`, which reads the body as step 4.2's `error_type` does |

A successful call is written with `log.info`, a failed one with `log.warning`, and the failure is then raised again: logging it does not handle it.

**No guest text.** The line never holds the guest's message, the draft, or anything from the booking. Logs are kept longer than conversations, read by more people, and copied into more systems. The request id is how a team points at a call without its content: the provider can look the request up by id. The tests send a message with a name, a room and the end of a card number, and check that none of it reaches any line.

**Never the error's message.** `str(error)` is not a fixed sentence: both SDKs build an error's message from the body of the reply (`_make_status_error_from_response` in anthropic 2.25.0 and openai 3.76.1), and a provider's error body can quote the request back, the guest's words with it. The recording `echoes_the_guest` is an invented 400 whose message does exactly that, and the tests check that none of it reaches the line. So the line keeps only fixed fields of the error: its class, `status_code`, and the `type` code from the body. That code is kept only when it is one of the twelve the pinned SDK names in `anthropic.types.shared.ErrorType` (`KNOWN_CODES`), and logged as `other` otherwise, so the field is safe by construction whatever a body holds; the invented recording `strange_code` puts guest words in it, and the tests check they never reach the line. A team that needs the full message to debug a failure looks the request up by its id, with the provider.

**What it is for.** These lines are what Module 6 adds up into a cost ledger, and what a team reads first when the front desk says drafts are slow. Following one guest's conversation across many calls, with a trace, is the work of [course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).

## Check questions

```question
id: one-line
prompt: A call is overloaded twice and answers on the third attempt. How many log lines does it write?
options:
  - "Three, one per attempt"
  - "One, with retries 2"
  - "Two, one for each failure"
answer: "One, with retries 2"
explanation: >-
  One line per call, written after the last attempt. A line per attempt would count three calls where the guest waited
  for one.
```

```question
id: no-guest-text
prompt: Which of these belongs in the log line?
options:
  - The guest's message, so the team can see what was asked
  - The provider's request id, so the provider can look the call up
  - The draft, so the team can check its quality
answer: The provider's request id, so the provider can look the call up
explanation: >-
  Logs live longer and travel further than conversations. The request id points at the call without its content.
```

```question
id: latency
prompt: What does latency_ms measure?
options:
  - The last attempt only
  - The whole call, from before the first attempt to after the last, waits included
  - The provider's own processing time
answer: The whole call, from before the first attempt to after the last, waits included
explanation: >-
  That is how long the guest waited for this call. The last attempt alone would hide the retries and their waits.
```

```question
id: warning-raise
prompt: A call fails after its retries. What does logged_draft do?
options:
  - Writes a warning line and returns None
  - Writes a warning line with the error's class, status and code, then raises the error again
  - Writes nothing, because the error is raised
answer: Writes a warning line with the error's class, status and code, then raises the error again
explanation: >-
  The line records the failure; the code above still decides what to do with it. Logging is not handling.
```

```question
id: why-structured
prompt: In your own words, why write named fields instead of a sentence such as "call to haiku took 2.1s after 1 retry"?
answer: >-
  Because named fields can be counted, filtered and added up by a machine: every call with retries above 1, the
  tokens per model per day, the slowest request ids. A sentence has to be read by a person, one at a time.
explanation: >-
  The same facts, written so that a dashboard, an alert and Module 6's ledger can all use them.
```

## Hands-on

`main.py` holds the settings, `FakeClock`, `recorded_client` (whose replies take the time recorded for them) and step 5.2's `worth_retrying`. Read `test_main.py` first, then write two functions:

- `call_fields(result, latency_seconds, attempts)`, the fields of the one line, for an answer or an error;
- `logged_draft(log, client, text, clock, sleep)`, the call with its retries, timed, and exactly one line.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/58   # this step's folder: 58 is step 5.6
python main.py
```

It makes one call that is overloaded once and then answers from the cache, and prints its one line.

## Recap and next

One structured line per call, after the last attempt: who was asked, the request id, the tokens, the whole latency, the retries and the outcome, and never any of the guest's words. **Next:** the recap goes back over Module 5, and Module 6 turns these numbers into a cost ledger and budgets.
