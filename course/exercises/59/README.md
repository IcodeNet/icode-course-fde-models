# Recap: what we learned

Module 5 decides who retries a model call and how long a guest waits in all: it reads what the SDKs already do, retries only what could succeed, in one layer of our own, paces calls by the providers' rate-limit headers, puts every attempt inside one deadline, falls back to another model only when that helps, and writes one log line per call. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 5.1 · What the SDKs already do

- **The problem.** The SDKs retry twice and wait up to ten minutes to read, and the Anthropic SDK waits as long as a reply asks, all before the code sees anything.
- **Our approach.** A copy of the client for guest-facing calls, with `with_options`: 20 seconds to read, 5 to connect, one retry; and `asked_wait`, the wait a reply asks for.
- **In production?** Yes. Teams keep one client per kind of call (guest-facing, overnight), each with its settings written down.

### 5.2 · Which errors to retry

- **The problem.** Retrying a wrong key or a bad request only adds cost and delay; retries in two layers multiply.
- **Our approach.** Each status by name; only 408, 409, 429, every status of 500 or more, and connection errors are retried, as the SDKs decide, with tenacity, three attempts at most, in one layer of our own with the SDK's retries off.
- **In production?** Yes, with the retry count in every log line (step 5.6).

### 5.3 · Pacing calls with the rate-limit headers

- **The problem.** A 429 is a request sent only to be refused, and the reply before it already said how much was left.
- **Our approach.** Requests and tokens left, and their resets, read from every reply with header names kept as settings, and a wait before a call that would not fit; never a wait on a number the reply did not give.
- **In production?** Yes, shared across the service's workers, with the names checked against each provider's page.

### 5.4 · One deadline for the whole answer

- **The problem.** Timeouts per attempt add up; the front desk feels the total.
- **Our approach.** One deadline; each attempt is limited in all, with `asyncio.timeout`, to the smaller of its cap and the time left, because the SDK's own timeout limits each wait for bytes, not the whole reply; each wait before a retry is capped at the time left; too little time left ends the answer.
- **In production?** Yes, one deadline per guest message, passed to every request of the answer: retries, streams and tool rounds.

### 5.5 · A fallback model or provider

- **The problem.** An overloaded model sends every message to a person, when another model could answer.
- **Our approach.** A fallback, chosen in settings, asked only on an overload; never on an error it would meet too, nor once the deadline has run out and left it no time; and an answer that says which model wrote it.
- **In production?** Yes, and watched: a week of fallback drafts is a sign to change the primary, not to hide.

### 5.6 · One log line per model call

- **The problem.** Every decision above is invisible unless written down, and logs must not carry the guest's words.
- **Our approach.** One structured line per call with structlog, after the last attempt: provider, model, request id, tokens, whole latency, retries, outcome, and an error's class, status and fixed error code, never its message; no guest text.
- **In production?** Yes. These lines feed Module 6's ledger and the team's dashboards.

## Check questions

```question
id: recap-who-retries
prompt: Who retries a model call in this module's code?
options:
  - The SDK, with its default retries
  - Our one layer of retries, with the SDK's turned off
  - Both, to be safe
answer: Our one layer of retries, with the SDK's turned off
explanation: >-
  One layer keeps every retry visible, counted and inside the deadline. Two layers multiply the requests.
```

```question
id: recap-fallback
prompt: Which failure is a reason to ask the fallback model?
options:
  - 401 Unauthorized
  - 529 Overloaded
  - 400 Bad Request
answer: 529 Overloaded
explanation: >-
  An overload is about the first service; the others fail the same way for any model.
```

```question
id: recap-deadline
prompt: In your own words, why does a deadline need to limit each attempt in all, not just stop the retries?
answer: >-
  Because one attempt can still run long after the deadline. The SDK's timeout limits each wait for bytes, so a reply
  that keeps sending a little at a time is never cut by it. Limiting the whole attempt to the time left, with
  asyncio.timeout, stops it at the deadline.
explanation: >-
  Stopping retries limits how many attempts start; the limit on the whole attempt limits how long the last one runs.
```

## Further reading

- [Anthropic SDK for Python](https://github.com/anthropics/anthropic-sdk-python): retries, timeouts and `with_options`
- [OpenAI SDK for Python](https://github.com/openai/openai-python): the same settings for OpenAI
- [tenacity](https://tenacity.readthedocs.io/en/latest/): retrying, stopping and waiting
- [pydantic-settings](https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/): settings from the environment
- [structlog](https://www.structlog.org/en/stable/): structured logging
- Course 1's [Module 4](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/40/README.md): timeouts, rate limits, retries and deadlines in general

**Next:** Module 6 counts what every call costs: tokens before sending, a ledger from these log lines' numbers, budgets, prompt caching and batches.
