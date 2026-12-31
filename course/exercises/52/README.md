# Which errors to retry

## Concept

Step 5.1 shows the SDK retrying on its own, by rules the hotel does not see in its own code. Retrying is a decision: another try costs money and time, and helps only when the failure could go away. A wrong key does not go away; an overloaded service often does. This step names each failure, decides which deserve another try, and moves the retries into one layer of the hotel's own code, with the SDK's turned off, so that every retry is visible, counted and limited in one place.

## Theory

**Each status by name.** Every error status has its own class in anthropic 2.25.0, all of them kinds of `APIStatusError`, with the status in `status_code`:

| Status | Name | What it means | Worth another try? |
|---|---|---|---|
| 408 | Request Timeout | the service gave up waiting for the request | yes |
| 409 | Conflict | the request clashed with another one | yes |
| 429 | Too Many Requests | a rate limit on the account (step 5.3 paces calls before it) | yes |
| 500 | Internal Server Error | something went wrong on the provider's side | yes |
| 502 | Bad Gateway | a server in front of the service got no good reply from it | yes |
| 503 | Service Unavailable (`ServiceUnavailableError`) | the service is down for a moment | yes |
| 504 | Gateway Timeout (`GatewayTimeoutError`) | a server in front of the service gave up waiting for it | yes |
| 529 | Overloaded | Anthropic's own status: the service is busy | yes |
| connection error | `APIConnectionError`, with `APITimeoutError` as one kind | the request never reached the service, or the reply never came | yes |
| 400 | Bad Request | the request is wrong: a bad parameter, a malformed message | no |
| 401 | Unauthorized | a wrong key | no |
| 403 | Forbidden | a key without permission for this | no |
| 404 | Not Found | a model or path that does not exist | no |
| 413 | Content Too Large | a request over the size limit | no |

The 5xx rows are one rule, not a list: both SDKs retry every status of 500 or more on their own (`tests/test_sdks.py`), and `worth_retrying` does the same, with `RETRYABLE` holding only 408, 409 and 429. In anthropic 2.25.0, 503, 504 and 529 have classes of their own, all kinds of `InternalServerError`. The rule behind the table: retry only what could succeed unchanged. Everything in the second half fails the same way every time, so a retry only adds cost and delay before the same error reaches a person. The OpenAI SDK raises its own `APIStatusError`, with the same `status_code`, so `worth_retrying` reads the status for both SDKs (the tests check 401, 429 and 500 from each). An error of the hotel's own, such as a `ValidationError` from Module 2, is never retried here; Module 2 decides about those.

**Retries with tenacity.** [tenacity](https://tenacity.readthedocs.io/en/latest/) is a Python library for retrying, and course 1's step 4.4 teaches it. `with_retries` uses its `Retrying`:

- `retry=retry_if_exception(worth_retrying)`: only the errors in the first half of the table;
- `stop=stop_after_attempt(3)`: three attempts in all, never more;
- `wait=wait_exponential_jitter(multiplier=0.5, max=4, jitter=0.5)`: half a second, then one second, each with up to half a second of jitter (tenacity's own formula is quoted in `tests/test_sdks.py`);
- `sleep=...`: the tests pass a function that only records, so nothing waits;
- `reraise=True`: when the attempts run out, the last error itself is raised, not tenacity's `RetryError`, so the caller still sees `InternalServerError` with its status.

**One layer, never two.** If the SDK keeps its own retries and the code adds three attempts, every attempt of ours can be three requests of the SDK's: nine requests for one draft, and waits from both layers added together. `one_layer` turns the SDK's off (`with_options(max_retries=0)`), so that one attempt of ours is one request, and the count the code sees is the count that happened. The tests count the requests to show it. With the SDK's retries off, the SDK no longer reads `x-should-retry` or `retry-after` either (step 5.1), and this layer does not read them: its waits are its own. Step 5.1's `asked_wait` shows how a team would read the asked wait, if it chose to obey it.

## Check questions

```question
id: wrong-key
prompt: A call fails with 401 Unauthorized. Is it worth another try?
options:
  - Yes, because the service may accept the key next time
  - No, because a wrong key fails the same way every time
  - Yes, but only once
answer: No, because a wrong key fails the same way every time
explanation: >-
  A 401 means the key is wrong. Retrying sends the same key again; a person has to fix the setting.
```

```question
id: overloaded-retry
prompt: Which of these is worth another try?
options:
  - 400 Bad Request
  - 529 Overloaded
  - 413 Content Too Large
answer: 529 Overloaded
explanation: >-
  An overloaded service is busy now and may not be in a second. A bad request and a request that is too large fail
  the same way every time.
```

```question
id: two-layers
prompt: The SDK keeps its default retries and the code tries three times. How many requests can one failing draft send?
options:
  - "3"
  - "6"
  - "9"
answer: "9"
explanation: >-
  Each of the code's three attempts is one call to the SDK, which sends up to three requests. One layer, with the SDK's
  retries off, keeps it at three.
```

```question
id: reraise
prompt: Why does with_retries pass reraise=True to tenacity?
options:
  - So that the call is retried for ever
  - So that the last error itself is raised when the attempts run out, with its class and status, not tenacity's RetryError
  - So that tenacity waits longer
answer: So that the last error itself is raised when the attempts run out, with its class and status, not tenacity's RetryError
explanation: >-
  Code above this step reads the error's class and status. Without reraise, it would see a RetryError that wraps it.
```

```question
id: own-errors
prompt: In your own words, why is a ValidationError of our own not retried here?
answer: >-
  Because it is not a failure of the call: the model answered, and the answer did not fit. Sending the same request
  again is not a fix for that; Module 2's single repair, with the reason, is the decision for those.
explanation: >-
  This layer retries failures to get an answer at all. What to do with an answer that is wrong is a different
  decision, made where the answer is read.
```

## Hands-on

`main.py` holds the settings, the recorded clients for both SDKs (the Anthropic one keeps the SDK's default retries, and "refused" is a connection that cannot be made) and `draft`, which puts the pieces together. Read `test_main.py` first, then write three functions:

- `worth_retrying(error)`, the table above, for both SDKs;
- `one_layer(client)`, a copy with the SDK's retries off;
- `with_retries(call, sleep)`, tenacity's `Retrying` with the settings above.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/52   # this step's folder: 52 is step 5.2
python main.py
```

## Recap and next

Each error has a name and a meaning, and only the ones that could succeed unchanged are retried, three attempts in all, in one layer of our own with the SDK's retries off. **Next:** step 5.3 reads how much of a rate limit is left from each reply, and waits before a 429 arrives.
