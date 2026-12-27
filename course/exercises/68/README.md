# Batches for work that can wait

## Concept

Steps 6.1 to 6.4 make each call cheaper and keep it inside a budget. Every one of those calls is still made while someone waits, so it goes out at once, at the normal price. Some work has nobody waiting: each night the hotel sorts the whole day's messages again (the overnight re-triage), to catch an urgent one the front desk missed. That work can be sent as one **batch**: many requests in one go, which the provider runs when it chooses, within a day, and which the code picks up later.

## Theory

**A batch is a list of ordinary requests, each with an id of yours.** Anthropic's Message Batches API takes `requests`, each a `custom_id` and the `params` of the request it would send on its own (`client.messages.batches.create`). OpenAI's Batch API takes a JSONL file, one request per line, with a `custom_id`, the `method`, the `url` (here `/v1/responses`) and the `body`: it is uploaded with `client.files.create(file=..., purpose="batch")` and started with `client.batches.create(input_file_id=..., endpoint="/v1/responses", completion_window="24h")`. The `custom_id` here is the hotel's own id for the message, so every answer can be put back with its message.

**It ends when it ends.** A batch is not answered at once. The SDK's own words: Anthropic's batches "can take up to 24 hours to complete", and each `expires_at` is "24 hours after creation"; OpenAI's `completion_window` takes only `"24h"` (anthropic 2.25.0 and openai 3.76.1, checked in `tests/test_sdks.py`). So the code **polls**: `wait_until_ended` asks for the batch (`batches.retrieve`) until its `processing_status` is `ended`, sleeping `POLL_SECONDS` (ten minutes) between asks, for at most `POLLS` asks (twelve hours in all), and then gives up with `BatchNotEnded`. What is not back by then waits for the morning staff.

**Results by custom id, never by position.** The results are a JSONL file, read with `client.messages.batches.results(batch_id)`, and the SDK says it plainly: "Results in the file are not guaranteed to be in the same order as requests. Use the `custom_id` field to match results to requests." The recordings return them out of order on purpose: matching by position would give one guest's answer to another guest's message. `anthropic_outcomes` and `openai_outcomes` key every outcome by `custom_id`.

**Not every item succeeds.** Each Anthropic result is `succeeded` (with a `message`), `errored` (with an `error`), `canceled` or `expired` (`MessageBatchResult`). OpenAI writes two files: the batch's `output_file_id` is "the file containing the outputs of successfully executed requests" and its `error_file_id` "the file containing the outputs of requests with errors" (openai 3.76.1's `Batch`), so `openai_outcomes` reads both. Each line has a `response` with a `status_code` and a `body`, or an `error`. And a request that ran is not yet an answer: a reply cut off by its token limit (`stop_reason` `max_tokens`, or a Response whose `status` is `incomplete`) or a refusal is not one either (steps 1.1 and 2.3), and nor is a reply with no text, which step 3.1 calls "the reply holds no draft". Only a complete answer is `Done`; everything else is `NotDone` with its reason. Every message that was sent gets an outcome: one that is in neither file, or not in Anthropic's results, is `NotDone("no result")`, and when the polls run out, `overnight` marks every message `NotDone("the batch had not ended")` rather than letting the error end the night's job. Treating a failed item as done would drop a message from the night's check without a word.

**What a batch is for, and what it is not.** A batch suits work nobody waits for: the nightly re-triage, the week's summaries, re-scoring old drafts. It is never for a guest's message: a guest cannot wait hours for a reply. A reply from a batch is billed like any other, by its `usage`, and anthropic 2.25.0's `Usage.service_tier` can say `batch`; how each provider prices a batch request against a single call is on its pricing page, and is not stated here. Step 6.2's ledger prices batch replies from the price list, like any other, with a line of their own if the price differs.

## Check questions

```question
id: by-custom-id
prompt: The results of a batch come back in a different order from the requests. How does the code find each message's answer?
options:
  - By position, because the provider keeps the order
  - By custom_id, the hotel's own id for each message, sent with each request
  - By the text of the answer
answer: By custom_id, the hotel's own id for each message, sent with each request
explanation: >-
  The SDK says results are not guaranteed to be in request order. Matching by position would put one guest's answer
  beside another guest's message.
```

```question
id: failed-item
prompt: One result is "errored" and one is "expired". What do they become?
options:
  - Done, with no text
  - NotDone, each with its reason, so the morning staff see them
  - They are left out
answer: NotDone, each with its reason, so the morning staff see them
explanation: >-
  Only a success is done. A failed item treated as done, or left out, drops a message from the night's check.
```

```question
id: never-for-guests
prompt: Why is a batch never used for a guest's message?
options:
  - Because a batch cannot hold one message
  - Because a batch can take up to 24 hours, and a guest is waiting
  - Because batches cannot use the Messages API
answer: Because a batch can take up to 24 hours, and a guest is waiting
explanation: >-
  A batch is for work nobody waits for, such as the overnight re-triage. Guest-facing calls are Module 5's: a
  deadline, retries and a fallback.
```

```question
id: polls
prompt: Why does wait_until_ended stop after POLLS asks?
options:
  - Because the SDK allows only 72 asks
  - Because a job that waits for ever never reports anything; after twelve hours, what is not back goes to the morning staff
  - Because each ask costs as much as a call
answer: Because a job that waits for ever never reports anything; after twelve hours, what is not back goes to the morning staff
explanation: >-
  A limit on the wait, like Module 5's deadline, so that the night ends with a report, not a hung job.
```

## Hands-on

`main.py` holds the settings, `GuestMessage`, `Done`, `NotDone`, `BatchNotEnded`, the day's messages (`DAY`), the recorded clients, `openai_input_lines` (an OpenAI batch file, given as an example) and `overnight`, the whole job. Read `test_main.py` first, then write five functions:

- `anthropic_requests(messages)`, one request per message with its custom id;
- `wait_until_ended(client, batch_id, sleep, polls, every)`, poll with a limit;
- `anthropic_outcomes(results)`, each result by its custom id, with failures and cut-off replies not done;
- `openai_outcomes(submitted, output, errors)` and `openai_line(item)`, both of OpenAI's files read, and an outcome for every id sent.

Press **Run tests**. Red at the start is normal. Two tests pass from the start, because they check given code: `test_the_overnight_job_polls_for_at_most_twelve_hours` checks the settings, and `test_the_openai_input_file_is_one_responses_request_per_line_with_its_custom_id` checks `openai_input_lines`.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/68   # this step's folder: 68 is step 6.5
python main.py
```

It sends the day's eight messages as one batch, polls three times, and prints each message's outcome.

## Recap and next

Work nobody waits for goes out as one batch: each request with the hotel's own id, polled with a limit, and read back by that id, never by position, from every file the provider writes, with every failure, cut-off reply and missing result kept for a person. **Next:** the recap goes back over Module 6, and Module 7 puts all the providers behind one interface of the hotel's own.
