# What the SDKs already do

## Concept

Module 4 leaves one question for later: when a stream breaks, should the code try again? Step 0.2 showed the first half of the answer: before your code hears about a failure, the SDK may already have tried the same request three times. This module decides who retries a model call, which failures deserve it, and how long a guest waits in all. Course 1's [step 4.1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/40/README.md) and [step 4.4](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/46/README.md) teach timeouts and retries in general; this module applies them to model calls and does not teach backing off again.

It starts with what is already there. Both SDKs come with retries and timeouts of their own, chosen for a script that can wait, not for a front desk where someone is watching the screen. This step reads those defaults, makes a copy of the client for a guest-facing call, and reads the wait a reply asks for.

## Theory

**The defaults.** In anthropic 2.25.0 and openai 3.76.1 (`_constants.py` in each, checked in `tests/test_sdks.py`):

| Setting | Default | What it means for a guest-facing call |
|---|---|---|
| `max_retries` | 2 | up to three requests for one call |
| `timeout` | 5 seconds to connect, 600 to read | up to ten minutes waiting for a reply to start, per request |
| the wait between retries | 0.5 seconds, doubling, at most 8, with some jitter | added to every retry |

Jitter is a small random change to each wait, so that many clients do not all try again at the same moment. With the defaults, one failing call can hold the front desk for a long time before your code sees anything.

**Which failures the SDK retries.** The Anthropic SDK retries a connection error, a timeout, and the statuses 408, 409, 429 and any status of 500 or more, such as 529, Anthropic's own status for an overloaded service (`_base_client.py`, quoted in `tests/test_sdks.py`). It never retries 401 Unauthorized, a wrong key: the same request would fail the same way. Step 5.2 names every status.

**What a reply can ask for.** A reply can carry headers that change what the SDK does next (both checked in `tests/test_sdks.py`):

- **`x-should-retry`.** `false` stops the retries, even for a 500; `true` makes the SDK retry, even a 400.
- **`retry-after-ms` and `retry-after`.** How long to wait before the next try: milliseconds first, then seconds. The Anthropic SDK does what they say, however long: in its own words, "If the API asks us to wait a certain amount of time, just do what it says", so a `retry-after` of 120 makes it sleep for two minutes. The OpenAI SDK does not retry when the wait asked for is longer than two minutes (`MAX_RETRY_AFTER_DELAY = 2 * 60`).

`asked_wait` reads the wait the same way as the Anthropic SDK, numbers only, and keeps only a finite wait of more than 0: a reply that says `inf`, `0` or `-5` asks for nothing a guest could wait for. A team that obeys the asked wait in its own retries (step 5.2) reads it like this, and a wait that does not fit in the time left (step 5.4) is not worth taking.

**A copy for calls a guest waits on.** `client.with_options(...)` returns a copy of the client with some settings changed, and leaves the client itself as it was. `guest_facing` makes one with 20 seconds to read and 5 to connect (`httpx2.Timeout(20, connect=5)`), and one retry. That timeout limits each wait for the next bytes, in each attempt, the retry included. It is no limit on the time in all: not on the whole answer, and not even on one request, because a reply that keeps sending a little at a time is never cut by it (`tests/test_sdks.py` shows this). Step 5.4 adds a limit on the whole. A call that can wait, such as the overnight re-triage of Module 6, keeps the defaults.

Each request carries its timeout to httpx2 (`request.extensions["timeout"]`), and the tests read it there, so they show the timeout that really goes out, not a setting nobody used.

## Check questions

```question
id: three-requests
prompt: With the SDK's defaults, a call meets a 500 every time. How many requests are sent before your code sees the error?
options:
  - "1"
  - "2"
  - "3"
answer: "3"
explanation: >-
  max_retries is 2 by default: the first request and two retries. Each can wait up to 600 seconds to read, with a
  growing wait between them.
```

```question
id: retry-after-anthropic
prompt: A 429 reply says retry-after 120. What does the Anthropic SDK do with its default retries on?
options:
  - It ignores the header and waits half a second
  - It waits 120 seconds before it tries again, because it does what the reply asks
  - It never retries a 429
answer: It waits 120 seconds before it tries again, because it does what the reply asks
explanation: >-
  The SDK's own comment says that if the API asks it to wait, it does. A guest at the front desk would be waiting
  too, which is why a guest-facing call needs a limit of its own (step 5.4).
```

```question
id: with-options-copy
prompt: What does client.with_options(timeout=..., max_retries=1) change?
options:
  - The client itself, for every call from now on
  - A copy of the client, which it returns; the client itself keeps its settings
  - Nothing until the next restart
answer: A copy of the client, which it returns; the client itself keeps its settings
explanation: >-
  with_options returns a new client with the changes. Calls that can wait keep using the original, with the defaults.
```

```question
id: per-request
prompt: guest_facing sets a 20-second read timeout and one retry. What do these settings limit the whole call to?
options:
  - 20 seconds in all
  - 40 seconds, two requests of 20 seconds
  - Nothing in all, because the read timeout limits each wait for bytes, in each request, not the total time
answer: Nothing in all, because the read timeout limits each wait for bytes, in each request, not the total time
explanation: >-
  A reply that sends a few bytes every few seconds never waits 20 seconds for the next ones, so it can run on, and the
  retry can do the same. Step 5.4 sets one deadline, with a limit on the whole of each attempt.
```

```question
id: should-retry-header
prompt: In your own words, what does x-should-retry false on a 500 reply tell the SDK, and why does it matter here?
answer: >-
  It tells the SDK not to retry, even though a 500 is usually worth another try. The service knows the same request
  will fail again, so retrying would only make the guest wait longer.
explanation: >-
  The reply can override the SDK's own rules both ways. The tests show it stopping a 500's retries.
```

## Hands-on

`main.py` holds the settings, `recorded_client` (with the SDK's own defaults on, because this step is about them) and `ask`. Read `test_main.py` first, then write two functions:

- `guest_facing(client)`, a copy with a short timeout and one retry;
- `asked_wait(headers)`, the wait a reply asks for, in seconds.

Press **Run tests**. Red at the start is normal. Three tests pass from the start: they show the SDK's own defaults.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/50   # this step's folder: 50 is step 5.1
python main.py
```

## Recap and next

Both SDKs retry twice and wait up to ten minutes to read, and the Anthropic SDK waits as long as a reply asks. A guest-facing call gets its own copy of the client, with a short timeout and one retry. **Next:** step 5.2 names every error by status and decides which are worth another try, in one layer of retries of our own.
