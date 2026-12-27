# Pacing calls with the rate-limit headers

## Concept

Step 5.2 retries a 429 Too Many Requests: the account has used up its rate limit, the most requests or tokens it may use in a stretch of time. A retry helps, after a wait, but the 429 itself was avoidable: each reply already says how much of the limit is left, and when it resets. Course 1's [step 4.3](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/44/README.md) builds a rate limiter, which spaces calls out by the hotel's own count. This step feeds it the provider's own numbers: read them from every reply, and wait before the next call when it would not fit, instead of sending it to be refused.

## Theory

**Two limits, not one.** A provider limits an account in at least two ways: the number of **requests** in a stretch of time, and the number of **tokens** (step 1.1's unit of input and output). They run out separately. A day of short messages can use up the requests while plenty of tokens are left; one long message with the hotel's whole information pack can use up the tokens with plenty of requests left. So `wait_before` checks both: no requests left means waiting for the requests to reset; fewer tokens left than the next call needs means waiting for the tokens to reset; both means the later of the two.

**Where the numbers are.** Each reply carries them in headers. The names below are the ones in the course plan, and the providers' own rate-limit pages are where they are to be checked: the pinned SDKs do not read these headers, so `tests/test_sdks.py` cannot prove them, and no web page was read for this step. That is why `read_limits` takes the names as settings (`HeaderNames`), not as text written into the code:

| What it says | Anthropic (as recorded) | OpenAI (as recorded) |
|---|---|---|
| requests left | `anthropic-ratelimit-requests-remaining` | `x-ratelimit-remaining-requests` |
| tokens left | `anthropic-ratelimit-tokens-remaining` | `x-ratelimit-remaining-tokens` |
| when the requests reset | `anthropic-ratelimit-requests-reset`, a timestamp | `x-ratelimit-reset-requests`, a time from now such as `6s` |
| when the tokens reset | `anthropic-ratelimit-tokens-reset`, a timestamp | `x-ratelimit-reset-tokens`, such as `1m30s` |

The given `reset_time` reads both forms. The recordings are invented, as their `_about` note says; a team checks the names and forms against the provider's page when it sets the settings, and a reply that does not carry them (or carries something unreadable, such as a timestamp with no time zone or a time from now too far off for Python's `datetime`) gives `None`, which never makes a call wait.

**Reading every reply.** The tests read the headers through the real SDK (`with_raw_response`, which gives the reply's headers beside the parsed body), so the code is tested on what the SDK hands over. A count that is missing, or not a whole number, is `None`; a reset that cannot be read is `None`. Pacing on a number the reply did not give would be guessing.

**What the wait does not do.** `wait_before` says how long to wait; it does not wait. The service decides what to do with the answer: wait if the time fits inside the guest's deadline (step 5.4), or hand the message to a person, or let an overnight job take it (Module 6). A wait that has already passed, or a reset that is unknown, is never a negative or made-up wait: it is 0.

## Check questions

```question
id: two-limits
prompt: A reply says 48 requests are left and 900 tokens are left. The next call needs about 1,500 tokens. What does wait_before do?
options:
  - No wait, because there are requests left
  - Waits until the tokens reset
  - Waits until the requests reset
answer: Waits until the tokens reset
explanation: >-
  The two limits run out separately. Requests are left, but the call would use more tokens than the account has left,
  so it waits for the token limit's reset.
```

```question
id: names-as-settings
prompt: Why does read_limits take the header names as settings instead of writing them in the code?
options:
  - Because Python cannot read headers by name
  - Because they differ by provider and are to be checked against the providers' own pages, so changing them must not need a change of code
  - Because the SDK reads them already
answer: Because they differ by provider and are to be checked against the providers' own pages, so changing them must not need a change of code
explanation: >-
  The pinned SDKs do not read these headers, so nothing in this course proves their names. Settings keep the names in
  one place that a team checks.
```

```question
id: unknown-limit
prompt: A reply carries no rate-limit headers at all. What does wait_before give?
options:
  - "0, because a limit the reply did not report never makes the call wait"
  - A long wait, to be safe
  - An error
answer: "0, because a limit the reply did not report never makes the call wait"
explanation: >-
  Pacing on a number nobody gave is guessing. When the provider says nothing, the 429 handling of step 5.2 is still
  there.
```

```question
id: both-out
prompt: No requests are left, resetting in 3 seconds, and too few tokens are left, resetting in 9. How long is the wait?
options:
  - "3 seconds"
  - "9 seconds"
  - "12 seconds"
answer: "9 seconds"
explanation: >-
  The call needs both limits, so it waits for the later reset. Adding them would wait longer than needed.
```

```question
id: why-pace
prompt: In your own words, why pace calls before a 429 instead of only retrying after one?
answer: >-
  Because a 429 is a request sent only to be refused: it costs time, and its retry waits anyway. Reading what is left
  from each reply lets the code wait the right amount first, or hand the message on, without the failed request.
explanation: >-
  Retries handle the failures you could not avoid. Pacing avoids the ones you could.
```

## Hands-on

`main.py` holds the two providers' `HeaderNames`, `Limits`, `reset_time` and `recorded_headers`, which gives the headers of a recorded reply as the SDK received them. Read `test_main.py` first, then write two functions:

- `read_limits(headers, names, now)`, the counts and reset times from one reply;
- `wait_before(limits, tokens_needed, now)`, the seconds to wait before the next call.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/53   # this step's folder: 53 is step 5.3
python main.py
```

## Recap and next

Each reply says how many requests and tokens are left and when they reset; the code reads both, from header names kept as settings, and waits before a call that would not fit, never on a number the reply did not give. **Next:** step 5.4 puts every wait, retry and timeout inside one deadline for the whole answer.
