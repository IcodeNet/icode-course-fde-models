# One deadline for the whole answer

## Concept

Steps 5.1 to 5.3 each limit one thing: one request's timeout, the number of attempts, the wait before a call. None of them limits what the front desk feels: how long the whole answer takes. Three attempts of 20 seconds each, with waits between them, is more than a minute. This step gives the answer one **deadline**, a moment it must be done by, and limits every attempt, in all, to the time that is left, so that retries, waits and slow replies can never add up past it. Course 1's Module 4 teaches timeouts and deadlines in general; here the deadline limits each attempt of a model call.

## Theory

**A deadline, not a duration.** `Deadline` remembers when the answer must be done (`ends_at`) on a clock, and `left()` says how much time remains. A duration ("20 seconds") is the same at every attempt; a deadline shrinks as time passes, so the second attempt knows how much of the guest's patience the first one used. The clock is `time.monotonic`, the one asyncio uses, so the deadline and the limits below agree.

**Each attempt's time, from the time left.** `attempt_timeout` gives the next attempt the smaller of two times: its own cap (`per_attempt_seconds`, 10), or the time left. With a 20-second deadline:

| Time | What happens | Time left | The attempt's time |
|---|---|---|---|
| 0 s | attempt 1 | 20 s | 10 s, the cap |
| 8 s | a 500; wait 1 s | | |
| 9 s | attempt 2 | 11 s | 10 s, the cap |
| 16 s | a 500; wait 1 s | | |
| 17 s | attempt 3 | 3 s | 3 s, the time left |
| 18 s | the answer | | |

**The SDK's timeout is not a limit on the whole reply.** An httpx2 timeout, and so the SDK's `timeout`, limits each phase of a request: connecting, sending, and each wait for the next bytes of the reply. A reply that sends a little every two seconds never waits ten seconds for its next bytes, so a 10-second timeout never cuts it, however long it takes in all (`tests/test_sdks.py` shows it with a server on this computer that sends its reply in pieces). So the deadline needs a check of its own on the whole attempt: `answer_by` uses the async client and runs each attempt inside `async with asyncio.timeout(<its time>)`, which cancels the attempt when its time is up, whatever it is waiting for, and raises the built-in `TimeoutError`. It still sends the same time to the SDK, with `client.with_options(timeout=..., max_retries=0)`, so that a reply that never starts is cut the same way. A `TimeoutError` is worth another try only if time is left for one. The SDK's retries are off, as in step 5.2, because a retry inside the SDK would not know about the deadline.

**The waits count too.** The wait before a retry is part of the guest's wait. `wait_before_retry` gives the policy's wait (1 second), or the time left if that is less, so a wait never runs past the deadline; the attempt after it then finds too little time left and stops.

**Too little left is the end.** When less than `least_seconds` (1 second) is left, `attempt_timeout` raises `DeadlineExceeded` instead of starting an attempt that cannot finish. `DeadlineExceeded` is not worth retrying, so it ends the answer at once, and the message goes to a person. Without that rule, the last attempt would start with a few milliseconds and fail, after the guest had already waited.

**Real time, scaled down.** `asyncio.timeout` works on the real clock, so the tests cannot use a clock of their own as step 5.6 does. Instead every time runs at a twentieth of its size (`SCALE`): `Policy().scaled(SCALE)` makes the 20-second deadline one real second, and `recorded_client` scales each recorded reply's time the same way. The tests give every time at full size and allow a little `TOLERANCE` for the computer's own delays. One delay no timeout can cut is work that holds the event loop: the SDK builds its types the first time it reads a reply, so `recorded_client` reads one of each first.

**Streams and tool calls.** A stream (Module 4) and a loop of tool calls (step 3.4) are more requests inside the same answer. The rule is the same: each request takes its time from the same deadline. This step shows it for retries of one request; the capstone (step 8.6) puts it in one place for all of them.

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
id: dribble
prompt: A reply sends a few bytes every 2 seconds and takes 21 seconds in all. The SDK's timeout is 10 seconds. What stops it at the deadline?
options:
  - The SDK's timeout, after 10 seconds
  - asyncio.timeout around the whole attempt, because the SDK's timeout limits each wait for bytes and no wait is over 2 seconds
  - Nothing can stop a reply that is still sending
answer: asyncio.timeout around the whole attempt, because the SDK's timeout limits each wait for bytes and no wait is over 2 seconds
explanation: >-
  An httpx2 timeout limits each phase of a request, not the total. A limit on the whole attempt, from the time left,
  is the deadline's own check.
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
  The first attempt's time is 10 seconds, so asyncio.timeout ends it at 10 seconds with a TimeoutError. After the
  one-second wait, one second is left, so attempt 2 gets one second and is cut too. Then too little time is left, so
  DeadlineExceeded ends the answer, at about 12 seconds, never 30.
explanation: >-
  The deadline turns a reply that never comes into a bounded wait, and then into a hand-over.
```

## Hands-on

`main.py` holds `Policy`, `Deadline`, `DeadlineExceeded`, `recorded_client` (an async client whose replies take the time recorded for them, scaled, and which gives up, as httpx2 does, only on a wait for bytes longer than the request's timeout) and step 5.2's `worth_retrying`. Read `test_main.py` first, then write three functions:

- `attempt_timeout(deadline, policy)`, the cap or the time left, and DeadlineExceeded when too little is left;
- `wait_before_retry(deadline, policy)`, the wait or the time left, never below 0;
- `answer_by(client, text, deadline, policy, sleep)`, step 5.2's retries with tenacity's `AsyncRetrying`, each attempt inside `asyncio.timeout` with its own time.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/54   # this step's folder: 54 is step 5.4
python main.py
```

## Recap and next

One deadline limits the whole answer; each attempt is limited in all, with `asyncio.timeout`, to the smaller of its cap and the time left, because the SDK's timeout limits each wait for bytes and not the whole reply; each wait is capped at the time left; and too little time left ends the answer instead of starting an attempt that cannot finish. **Next:** step 5.5 asks another model or provider when the first is overloaded.
