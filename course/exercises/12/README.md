# The same request through the Responses API

## Concept

Step 1.1 reads every part of a reply, but only from one provider. The Acme Riverside Hotel wants to be able to use OpenAI too, and OpenAI's SDK has its own request shape and its own reply, with different names for the same facts: `instructions` instead of `system`, output items instead of content blocks, a `status` instead of a `stop_reason`. This step sends the same guest message, with the same least data, through OpenAI's **Responses API**, the SDK's primary API ([OpenAI SDK README](https://github.com/openai/openai-python#usage)), and reads the answer into the same `Reply`. One more difference matters for the guest's data: by default the Responses API stores the reply on OpenAI's side for later retrieval.

## Theory

**The request.** `client.responses.create(...)` sends `POST https://api.openai.com/v1/responses`, with the key as `Authorization: Bearer <key>`.

| Messages API (step 1.1) | Responses API | What it holds |
|---|---|---|
| `system` | `instructions` | the instructions for the model |
| `messages` | `input` | the conversation: a string for one user message, or a list of items |
| `max_tokens` | `max_output_tokens` | the most tokens the reply may have; in the Responses API this includes reasoning tokens |
| (no equivalent store parameter) | `store` | whether OpenAI keeps the response for later retrieval |

**`store` decides what OpenAI keeps.** The SDK's own description of `store` says that it defaults to true when it is left out, and that a stored response is kept for at least 30 days, subject to OpenAI's data retention exceptions. A one-off draft has no reason to be kept, so `ask` sends `store=False`. Step 1.4 needs a stored response to continue a conversation, and weighs that against what it keeps. The SDK also has `safety_identifier`, an id for the end user that helps OpenAI detect abuse; its description recommends hashing a username or email address so that no identifying information is sent, the same rule as Anthropic's `metadata.user_id`.

**The reply.** The SDK reads the JSON into a `Response`:

| Field | What it holds |
|---|---|
| `id` | the response's id: `resp_acme_…` in the recordings |
| `output` | a list of **output items**, each with a `type`: `message` (the answer, with `output_text` or `refusal` parts), `reasoning` (the model's reasoning, with a `summary` and sometimes its `content`), and `function_call` for your tools (Module 3) |
| `output_text` | a property the SDK adds: the text of every `output_text` part of every `message` item, joined. It leaves out reasoning items and refusals |
| `status` | one of `completed`, `failed`, `in_progress`, `cancelled`, `queued` or `incomplete` (the SDK's `ResponseStatus`) |
| `incomplete_details` | why a response is incomplete: `reason` is one of `max_output_tokens`, `max_messages`, `content_filter`, `steered` or `reasoning_deadline_exceeded` |
| `error` | for a failed response, a `code` and a `message` |
| `usage` | the tokens: `input_tokens`, with `input_tokens_details` as a breakdown of it (`cached_tokens` read from the cache, `cache_write_tokens` written to it), and `output_tokens`, with `output_tokens_details.reasoning_tokens` as a breakdown of it |
| `_request_id` | OpenAI's id for the request, from the reply's `x-request-id` header |

**Three traps.**

- **`output_text` is there whatever the status.** A response cut off at `max_output_tokens` has `status` `incomplete` and still has half a sentence in `output_text`. Read `status` first, as step 1.1 reads `stop_reason` first.
- **A refusal can be `completed`.** When the model declines, the message holds a `refusal` part instead of `output_text`, and the status is still `completed`. `output_text` is then empty. `to_reply` treats it as Anthropic's `refusal` stop reason: not an answer.
- **The token counts mean different things.** In the Messages API the total input is `input_tokens` plus the two cache counts. In the Responses API `input_tokens` is already the total, and `cached_tokens` is part of it: adding them would count the cache twice. Our `Reply` holds the same meaning, the total input, from both.

| Our `Reply` | From a `Message` (step 1.1) | From a `Response` (this step) |
|---|---|---|
| `finished` | `stop_reason == "end_turn"` | `status == "completed"` and no refusal |
| `text` | every text block, when finished | `output_text`, when finished |
| `stopped_because` | the `stop_reason` | `completed`, `refusal`, `incomplete: <reason>`, `failed: <code>` or the status |
| `input_tokens` | the sum of the three input counts | `input_tokens` |
| `output_tokens` | `output_tokens` | `output_tokens`, reasoning included |
| `request_id` | from `request-id` | from `x-request-id` |

## Check questions

```question
id: incomplete-text
prompt: A response has status "incomplete", incomplete_details.reason "max_output_tokens", and output_text holds two sentences. What does to_reply return?
options:
  - A finished Reply with those two sentences
  - 'A Reply that is not finished, with no text, stopped because "incomplete: max_output_tokens"'
  - An error, because the response is incomplete
answer: 'A Reply that is not finished, with no text, stopped because "incomplete: max_output_tokens"'
explanation: >-
  output_text joins whatever text the message holds, even when the model was cut off. The status says the answer is
  not complete, so it is not passed on as one.
```

```question
id: store-default
prompt: ask sends no store field. What does OpenAI do with the response, according to the SDK's description of store?
options:
  - 'Nothing: responses are never kept'
  - It keeps it for later retrieval, for at least 30 days, because store defaults to true
  - It keeps it only when the request names a previous_response_id
answer: It keeps it for later retrieval, for at least 30 days, because store defaults to true
explanation: >-
  Leaving store out means true. A draft reply to a guest holds personal data, so a one-off call sends store=False and
  nothing is kept for later retrieval. Step 1.4 needs a stored response for a conversation, and says what that keeps.
```

```question
id: reasoning-item
prompt: A response's output is a reasoning item, then a message. Which text is the answer?
options:
  - The reasoning item's summary, then the message's text
  - The message's output_text parts only
  - The reasoning item's content, because it is longer
answer: The message's output_text parts only
explanation: >-
  A reasoning item is the model's working, not its answer to the guest. The SDK's output_text property reads message
  items only, which is why to_reply uses it once the status is completed.
```

```question
id: cached-total
prompt: A Responses API usage has input_tokens 1812 with cached_tokens 1800. How many input tokens is the call charged for?
options:
  - "12"
  - "1812"
  - "3612"
answer: "1812"
explanation: >-
  input_tokens_details is a breakdown of input_tokens, so 1800 of the 1812 came from the cache. The Messages API counts
  the other way round: its cache counts are added to input_tokens. Module 6 prices cached tokens.
```

## Hands-on

`main.py` holds the same booking and message as step 1.1, `Reply`, `recorded_client`, `guest_input` and `refused`. Write two functions, and read `test_main.py` first:

- `ask(client, booking, text)` sends exactly the five fields its docstring names, with `store=False`.
- `to_reply(response)` reads a `Response` into a `Reply`, following its docstring: status first, refusals, the incomplete reason and the error code, and the tokens with their meaning kept.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/12   # this step's folder: 12 is step 1.2
python main.py
```

It reads the six recorded responses into `Reply` records, then prints the body of the last request.

## Recap and next

You send the same request through both providers' APIs, keep it off the provider's storage when it does not need to be kept, and read both kinds of reply into one `Reply` with the same meaning. **Next:** step 1.3 records real replies, from a free local model or a paid key, so that tests like these replay real answers instead of written ones.
