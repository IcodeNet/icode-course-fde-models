# The Messages API, piece by piece

## Concept

Module 0 left the call itself as given. In step 0.2, `ask` is given, and the safe version reads only two parts of the reply: `stop_reason` and the text. Nothing looks at what the request carries to the provider, or at the rest of what comes back: the other kinds of content block, the token counts the call is charged in, and the id the provider gives the request. This step takes one request apart, end to end, with Anthropic's Messages API.

The Acme Riverside Hotel's front desk wants a draft reply to a guest who asks when breakfast starts on Sunday. The hotel holds the guest's whole booking record: name, email, phone, the last four digits of a card, the room, the dates, and a note about a nut allergy. The model needs almost none of it. Everything you put in a request leaves the hotel and reaches the provider, so the request carries the least personal data the answer needs: here, a first name to greet the guest and the room type. Then you read the reply into a `Reply` of our own, a typed record with the same five facts whichever provider answered. Step 1.2 builds the same `Reply` from OpenAI's Responses API.

## Theory

**The request, as the SDK sends it.** `client.messages.create(...)` sends `POST https://api.anthropic.com/v1/messages`. The tests read the request that `httpx2.MockTransport` receives, so you can see all of it:

| Part | What it holds | Where it comes from |
|---|---|---|
| `authorization` header | `Bearer <your key>` | the `api_key` you pass; the tests pass `test-key-not-real` |
| `anthropic-version` header | `2026-10-21`, the version of the API that anthropic 2.25.0 speaks | the SDK |
| `user-agent` and `x-stainless-*` headers | the SDK's version, the operating system, the processor type and the Python version | the SDK, on every request |
| `model` | the model's name, such as `claude-haiku-5-5` | you |
| `max_tokens` | the most tokens the reply may have; required | you |
| `system` | the instructions for the model, apart from the conversation | you |
| `messages` | the conversation: turns with a `role` (`user` or `assistant`) and `content` | you |

The SDK's own description of `messages` says that the model works on alternating `user` and `assistant` turns, and that two turns in a row with the same role are combined into one; step 1.4 sends a whole conversation. `messages.create` in anthropic 2.25.0 has no `temperature`, `top_p` or `top_k` parameter (`tests/test_sdks.py` checks its signature). Prompting is not this course's subject: [Prompt engineering with local models](https://github.com/IcodeNet/icode-course-prompt-engineering) teaches how to write the system prompt and the message.

**What leaves the hotel.** The provider receives the whole body, and the headers. Three rules follow:

- **Send what the answer needs, and nothing else.** A question about breakfast needs a first name and, at most, the room type. The surname, email, phone, card, room number, booking id, dates and notes stay in the hotel's own system. The allergy is health information, the most sensitive thing in the record, and a breakfast time does not need it. A later step that needs one more fact adds that one fact.
- **An id for the guest is an opaque one.** The request's optional `metadata.user_id` helps the provider detect abuse. The SDK's own description says it should be a uuid, a hash or another opaque value, never a name, an email address or a phone number.
- **Where it is processed is a setting.** `inference_geo` in the request, or the workspace's default, chooses the region where the model runs (the SDK's `MessageCreateParams`). How long the provider keeps a request is set by its terms and your organisation's data settings, not by the request; [course 7, Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship), covers both for a customer.

**The reply.** The SDK reads the JSON into a `Message`:

| Field | What it holds |
|---|---|
| `id` | the message's id: `msg_acme_…` in the recordings |
| `content` | a list of **content blocks**, each with a `type`: `text`, `thinking` (the model's reasoning, when it is asked to think first), `tool_use` (a request to run one of your tools, Module 3) and others for the provider's own tools |
| `stop_reason` | why the model stopped (below) |
| `usage` | the tokens the call is charged for |
| `_request_id` | the provider's id for the request, from the reply's `request-id` header: the id a support ticket or a log line names. Despite the underscore it is public, and it exists only on a reply read from the API |

**Every `stop_reason`.** The SDK's `StopReason` type in anthropic 2.25.0 has eight values, and its description of `Message` says what each means:

| `stop_reason` | It means | An answer? |
|---|---|---|
| `end_turn` | the model reached a natural stopping point | Yes |
| `max_tokens` | the reply reached your `max_tokens`, or the model's maximum | No: cut off |
| `stop_sequence` | the model wrote one of your `stop_sequences` | Not in this course, which sets none |
| `tool_use` | the model asks to run one or more tools | No: your code decides and replies (Module 3) |
| `pause_turn` | the API paused a long-running turn; to continue, send the reply back as it is | No: not finished |
| `refusal` | the provider's safety checks stepped in | No: a person reads the message |
| `model_context_window_exceeded` | the model reached the limit of what it can hold in one call | No: the conversation is too long (Module 6) |
| `schema_enforcement_failed` | the reply did not keep to the schema you asked for | No: Module 2 handles it |

A reply that stops for a tool can still hold text ("Let me look up Sunday's breakfast times."), and that text is not the answer. So `finished` is true only for `end_turn`, and a `Reply` that did not finish carries no text.

**Usage.** `usage.input_tokens` and `usage.output_tokens` are the base counts. When prompt caching is used (Module 6), `cache_creation_input_tokens` and `cache_read_input_tokens` count the input written to and read from the cache, and the SDK's description of `Message.usage` says that the total input is the sum of the three. Our `Reply` keeps that total, because it is what the call is charged for, at the provider's prices. A reply cut off at `max_tokens` is still charged for every token it wrote.

**Our own `Reply`.** Why not pass the SDK's `Message` around? Because every part of the hotel's code would then depend on one provider's types, and step 1.2's `Response` has different names for the same facts. `Reply` keeps five: the text, whether it finished, why it stopped, the tokens, and the request id. Module 7 builds on the same idea, with one interface of our own in front of every provider.

## Check questions

```question
id: least-data
prompt: The model drafts a reply about breakfast times. Which part of the booking should the request carry?
options:
  - The whole booking record, so the model has every fact it might need
  - The guest's first name and the room type, and nothing else from the booking
  - Nothing at all, not even the first name
answer: The guest's first name and the room type, and nothing else from the booking
explanation: >-
  Everything in a request reaches the provider. A first name lets the draft greet the guest, and the room type is the
  only booking fact a breakfast answer might use. The surname, contact details, card, room number and the allergy in
  the notes are not needed, so they stay in the hotel's own system.
```

```question
id: tool-use-not-answer
prompt: A reply has stop_reason "tool_use" and a text block saying "Let me look up Sunday's breakfast times." What does to_reply return?
options:
  - A finished Reply whose text is that sentence
  - A Reply that is not finished, with no text, and stopped_because "tool_use"
  - An error, because the reply holds a tool_use block
answer: A Reply that is not finished, with no text, and stopped_because "tool_use"
explanation: >-
  The model has asked the code to run a tool and is waiting for the result. Its sentence is a step on the way, not the
  answer to the guest. Module 3 runs the tool and sends the result back.
```

```question
id: first-block
prompt: Why does reading message.content[0].text go wrong?
options:
  - The first block can be a thinking block, and an answer can be split over several text blocks
  - content is a dictionary, not a list
  - The SDK puts the text in the last block
answer: The first block can be a thinking block, and an answer can be split over several text blocks
explanation: >-
  content is a list of blocks of several types. A model asked to think first starts with a thinking block, which has
  no text field, and a reply can hold more than one text block. Join the text of every text block, in order.
```

```question
id: usage-cache
prompt: A reply's usage has input_tokens 12, cache_read_input_tokens 1800 and output_tokens 14. How many input tokens is the call charged for?
options:
  - "12"
  - "1812"
  - "1826"
answer: "1812"
explanation: >-
  The SDK's description of usage says the total input is input_tokens plus cache_creation_input_tokens plus
  cache_read_input_tokens. Output tokens are counted apart. Cached tokens usually cost less, and Module 6 prices them.
```

```question
id: request-id-use
prompt: In your own words, why keep the request id in the Reply?
answer: >-
  It is the provider's own name for this one request. A log line or a support ticket that gives it lets the provider
  find exactly that call, without anyone copying the guest's message into the ticket.
explanation: >-
  Step 0.2 kept guest text out of reasons; the request id is how you point at a call without its content. Module 5
  puts it in one log line per call.
```

## Hands-on

`main.py` holds the booking (`BOOKING`), the guest's message, `Reply`, `recorded_client` and `ask`. Write two functions, and read `test_main.py` first:

- `guest_messages(booking, text)` returns the request's `messages`: one user turn with the guest's first name, the room type and the message, in the exact lines its docstring gives, and nothing else from the booking.
- `to_reply(message)` reads a `Message` into a `Reply`, following its docstring: finished only on `end_turn`, the text of every text block, the total input tokens, and the request id.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/10   # this step's folder: 10 is step 1.1
python main.py
```

It reads the six recorded replies into `Reply` records, then prints the body of the last request: exactly what would have left the hotel.

## Recap and next

You know everything a Messages API request carries, you send the least personal data the answer needs, and you read every part of the reply, with all eight stop reasons, into a `Reply` of our own. **Next:** step 1.2 sends the same request through OpenAI's Responses API and builds the same `Reply` from its answer.
