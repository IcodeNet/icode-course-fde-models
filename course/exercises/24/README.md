# When the shape still fails

## Concept

Steps 2.1 and 2.2 put a schema in the request, and both leave the same gap. Both SDKs' `parse` validate the reply's text before they return, so a reply cut off in its JSON raises `ValidationError` with either SDK, and so does an Anthropic refusal written in words; the code never learns why the reply failed. (An OpenAI refusal is a `refusal` part, which `parse` does not validate: it returns with `output_parsed` set to `None`, and only an explicit check, as in step 2.2, tells it from a reply with no answer.) A person reading "the reply is not a triage" cannot tell a refusal from a reply that ran out of tokens, and the code cannot tell a failure worth one more request from one that will fail the same way again.

This step reads why first, then validates. For each provider, the code reads the stop reason or the status, and only then the text. A reply that finished but broke the schema gets **one repair**: the same request once more, with a note that names what was wrong. Everything else goes to a person straight away, and a repair that fails goes to a person too. There is never a loop.

## Theory

**Read why first.** To read the stop reason before anything is validated, the requests use `create`, not `parse`, with the same schema that `parse` would send: `OUTPUT_FORMAT`, made with the SDK's public `anthropic.transform_schema(Triage)`, and `TEXT_FORMAT`, which is `Triage.model_json_schema()` with `strict: true`, because step 2.2 showed that the OpenAI SDK changes nothing in `Triage`'s schema. This step's first tests check that each is exactly what `parse` sends. Then `validate` checks the text with `Triage.model_validate_json`, as `parse` would, and names the fields that are wrong by step 0.2's rule: a field `Triage` does not have is "an unknown field", never its name, because the reply chooses that name.

**What each failure means, and whether a repair can fix it.** The Messages API's meanings come from the SDK's description of `stop_reason` (`types/message.py` in anthropic 2.25.0), and the Responses API's from its `status` and `incomplete_details` (step 1.2):

| What came back | It means | Repaired? |
|---|---|---|
| `stop_reason` `end_turn`, and the text breaks the schema | the model finished, and the reply does not fit | Once |
| `stop_reason` `schema_enforcement_failed` | in the SDK's words, "the model's output didn't match the schema of your output format": "Discard the response" | Once, without the discarded reply |
| `stop_reason` `refusal` | in the SDK's words, classifiers "intervened to handle a possible policy violation" | Never: a person reads the message |
| `stop_reason` `max_tokens` | the reply reached your limit | Never: the same request stops at the same limit |
| any other stop: `pause_turn`, `tool_use`, `stop_sequence`, `model_context_window_exceeded` | not a finished answer (step 1.1) | Never |
| `status` `completed`, and `output_text` breaks the schema | the model finished, and the reply does not fit | Once |
| `status` `completed`, with a `refusal` part | the model refused | Never |
| `status` `incomplete`, with a reason such as `max_output_tokens` or `content_filter` | the reply stopped before it finished | Never, even when its text parses |
| `status` `failed`, or none | the response did not complete | Never |

The rule behind the table: a repair helps only when the model could give a different, fitting answer to the same request with a note. A refusal is not a mistake to correct, and asking again with "please keep to the schema" turns a refusal into pressure. A reply cut off at `max_tokens` needs a different limit, and the limit is a decision about money (Module 6's budget), not something to raise in a loop. One case slips through: a refusal written in words with `stop_reason` `end_turn`, which only an endpoint that does not enforce the schema can send, fails validation like any broken reply and gets one repair, because the code cannot tell it from a mistake; if the repair fails too, a person reads the message.

**One repair, and what it sends.** The repair is the original request once more, with one extra piece: `REPAIR_NOTE`, filled in with the reason, as a second text block after the guest's message (Messages API) or a second user turn (Responses API). It names the fields that were wrong. It does not send the broken reply back: for `schema_enforcement_failed` the SDK says to discard it, and for the others the note is enough. Each repair is one more request, and every request is charged, so `with_one_repair` makes at most two, whatever comes back.

**Why never a loop.** A loop of "try again until it fits" has no end on the replies that never fit, and each turn costs money and time while the guest waits. Course 1's [step 4.4](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/46/README.md) caps every retry; Module 5 puts every model call inside one deadline. Here the cap is one repair, and the recorded clients refuse a third request, so a loop fails the tests instead of running for ever.

**The repair is not the SDK's retry.** The SDK retries a request that failed to reach an answer: a connection error, or a status such as 429 Too Many Requests (a rate limit) or 529 Overloaded (the service is busy), as Module 5 shows. It does not look at the text. A repair is a decision of our own about a reply that came back. `recorded_anthropic` and `recorded_openai` pass `max_retries=0`, so one request in the tests is one request on the wire.

## Check questions

```question
id: refusal-never-repaired
prompt: The first reply has stop_reason "refusal". What does with_one_repair do?
options:
  - Sends the request again with the repair note
  - Hands the message to a person, with no second request
  - Sends the request again with no note
answer: Hands the message to a person, with no second request
explanation: >-
  A refusal means the provider's classifiers stepped in, not that the reply broke the schema. Asking again with a note
  that says "keep to the schema" treats it as a mistake; a person reads the message instead.
```

```question
id: max-tokens-not-repaired
prompt: Why is a reply cut off at max_tokens not repaired?
options:
  - Because the SDK has already retried it
  - Because the same request stops at the same limit, and raising the limit is a decision about cost, not a loop
  - Because a cut-off reply is always a refusal
answer: Because the same request stops at the same limit, and raising the limit is a decision about cost, not a loop
explanation: >-
  A repair sends the same request with a note, under the same max_tokens. If the answer did not fit, it still will not.
  Module 6 sets limits from a budget.
```

```question
id: enforcement-failed
prompt: What does the SDK's description say to do with a reply whose stop_reason is schema_enforcement_failed?
options:
  - Parse it anyway, because most of it is right
  - Discard the response, and do not run its tool calls
  - Send it back to the model as the assistant's turn
answer: Discard the response, and do not run its tool calls
explanation: >-
  The model's output did not match the schema. The repair here discards it and asks once more, with a note, without
  sending the discarded reply back.
```

```question
id: how-many-requests
prompt: A message's first reply breaks the schema, and so does the repair. How many requests are made in all?
options:
  - "1"
  - "2"
  - "3, one for each try the SDK makes"
answer: "2"
explanation: >-
  The first request and one repair. After that the message goes to a person, with the reason and "after one repair".
  The tests' clients pass max_retries=0, so the SDK adds no requests of its own.
```

```question
id: why-create
prompt: In your own words, why does this step call create with the schema instead of parse?
answer: >-
  parse validates the text before it returns, so a reply that does not fit raises before the code can read the stop
  reason or the status. With create, the code reads why the reply ended first, and validates only a finished reply.
explanation: >-
  The schema sent is the same either way (this step's first test checks it); only the order of the checks changes, and
  the order decides whether the reason a person sees is the true one.
```

## Hands-on

`main.py` holds both providers' settings, `Triage`, `ForAPerson`, `Failed`, the two schemas, the recorded clients, the two `ask_` functions that make one request each, and `field_name`. Read `test_main.py` first, then write four functions:

- `validate(text)`, the text of a finished reply as a `Triage`, or a repairable `Failed` naming the wrong fields;
- `check_message(message)`, the Messages API's stop reason first, then `validate`;
- `check_response(response)`, the Responses API's status and a refusal first, then `validate`;
- `with_one_repair(attempt)`, at most two attempts, the second only for a repairable failure.

Press **Run tests**. Red at the start is normal. One test passes from the start: it checks the two given schemas against what each SDK's `parse` sends.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/24   # this step's folder: 24 is step 2.3
python main.py
```

It sorts one message against several recorded pairs of replies, and prints what came of each and how many requests it took.

## Recap and next

The code reads why a reply ended before it validates the text, for both providers. A finished reply that breaks the schema gets one repair with the reason; a refusal, a reply cut off at the limit and an incomplete response go to a person at once; and no message ever costs more than two requests. **Next:** step 2.4 checks the rules a schema cannot hold: a room that exists in the hotel, and a date that is not in the past.
