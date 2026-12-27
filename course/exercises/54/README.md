# One deadline for the whole answer

## Concept

Steps 5.1 to 5.3 each limit one thing: one request's timeout, the number of attempts, the wait before a call. None of them limits what the front desk feels: how long the whole answer takes. Three attempts of 20 seconds each, with waits between them, is more than a minute. This step gives the answer one **deadline**, a moment it must be done by, and takes every attempt's timeout from the time that is left, so that retries can never add up past it. Course 1's Module 4 teaches timeouts and deadlines in general; here the deadline drives the SDK's own timeout, attempt by attempt.

## Theory

**A deadline, not a duration.** `Deadline` remembers when the answer must be done (`ends_at`) on a clock, and `left()` says how much time remains. A duration ("20 seconds") is the same at every attempt; a deadline shrinks as time passes, so the second attempt knows how much of the guest's patience the first one used. The tests use a clock of their own (`FakeClock`), which each recorded reply moves on by the time it takes, so nothing really waits and the numbers are exact.

**Each attempt's timeout, from the time left.** `attempt_timeout` gives the next attempt the smaller of two times: its own cap (`PER_ATTEMPT_SECONDS`, 10), or the time left. With a 20-second deadline:

| Time | What happens | Time left | The attempt's timeout |
|---|---|---|---|
| 0 s | attempt 1 | 20 s | 10 s, the cap |
| 8 s | a 500; wait 1 s | | |
| 9 s | attempt 2 | 11 s | 10 s, the cap |
| 16 s | a 500; wait 1 s | | |
| 17 s | attempt 3 | 3 s | 3 s, the time left |
| 18 s | the answer | | |

Each attempt sends its timeout to the SDK with `client.with_options(timeout=..., max_retries=0)`, so the SDK itself stops waiting at the deadline: a reply that would take 30 seconds becomes an `APITimeoutError` when the attempt's time is up, and that is worth another try only if time is left for one. The SDK's retries are off, as in step 5.2, because a retry inside the SDK would not know about the deadline.

**Too little left is the end.** When less than `LEAST_SECONDS` (1 second) is left, `attempt_timeout` raises `DeadlineExceeded` instead of starting an attempt that cannot finish. `DeadlineExceeded` is not worth retrying, so it ends the answer at once, and the message goes to a person (step 5.5 can fall back first). Without that rule, the last attempt would start with a few milliseconds and fail, after the guest had already waited.

**Streams and tool calls.** A stream (Module 4) and a loop of tool calls (step 3.4) are more requests inside the same answer. The rule is the same: each request takes its timeout from the same deadline. This step shows it for retries of one request; the capstone (step 8.6) puts it in one place for all of them.

## Check questions

```question
id: deadline-vs-timeout
prompt: Each attempt has a 10-second timeout and there are three attempts. Without a deadline, how long can the answer take?
options:
  - 10 seconds
  - More than 30 seconds, with the waits between attempts
  - 20 seconds
answer: More than 30 seconds, with the waits between attempts
explanation: >-
  A timeout limits one attempt. Three attempts and two waits add up. A deadline limits the whole answer, so the last
  attempts get less.
```

```question
id: third-timeout
prompt: The deadline has 3 seconds left when attempt 3 starts, and the cap is 10. What is attempt 3's timeout?
options:
  - "10 seconds"
  - "3 seconds"
  - "13 seconds"
answer: "3 seconds"
explanation: >-
  The smaller of the cap and the time left. A 10-second timeout would let the guest wait 7 seconds past the deadline.
```

```question
id: too-little
prompt: Half a second is left before the deadline. What happens?
options:
  - One more attempt starts, with a half-second timeout
  - DeadlineExceeded is raised, no attempt starts, and the message goes to a person
  - The deadline is extended
answer: DeadlineExceeded is raised, no attempt starts, and the message goes to a person
explanation: >-
  An attempt that cannot finish is not worth starting. Less than LEAST_SECONDS left ends the answer.
```

```question
id: sdk-retries-off
prompt: Why does each attempt use max_retries=0?
options:
  - Because the SDK cannot retry with a timeout set
  - Because a retry inside the SDK does not know about the deadline, and would add attempts the code cannot see
  - Because it makes each request faster
answer: Because a retry inside the SDK does not know about the deadline, and would add attempts the code cannot see
explanation: >-
  One layer of retries, step 5.2's rule. Here it also keeps every attempt inside the deadline.
```

```question
id: hangs
prompt: In your own words, what happens to a reply that would take 30 seconds, when the deadline is 12 seconds away?
answer: >-
  The first attempt's timeout is 10 seconds, so the SDK stops waiting at 10 seconds with an APITimeoutError. After the
  one-second wait, one second is left, so attempt 2 gets a one-second timeout and also times out. Then too little time
  is left, so DeadlineExceeded ends the answer, at about 12 seconds, never 30.
explanation: >-
  The deadline turns a reply that never comes into a bounded wait, and then into a hand-over.
```

## Hands-on

`main.py` holds the settings, `FakeClock`, `Deadline`, `DeadlineExceeded`, `recorded_client` (whose replies take the time recorded for them, and time out when that is longer than the request's timeout) and step 5.2's `worth_retrying`. Read `test_main.py` first, then write two functions:

- `attempt_timeout(deadline, cap)`, the cap or the time left, and DeadlineExceeded when too little is left;
- `answer_by(client, text, deadline, sleep)`, step 5.2's retries, each attempt with its own timeout.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/54   # this step's folder: 54 is step 5.4
python main.py
```

## Recap and next

One deadline limits the whole answer; each attempt's timeout is the smaller of its cap and the time left, sent to the SDK with its retries off; and too little time left ends the answer instead of starting an attempt that cannot finish. **Next:** step 5.5 asks another model or provider when the first is overloaded or the deadline runs out.
