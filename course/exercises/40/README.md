# Server-sent events from the Messages API

## Concept

Modules 1 to 3 wait for the whole reply before they read any of it. A draft of a few sentences can take many seconds to write, and to a member of staff at the front desk a blank screen for twenty seconds looks broken. **Streaming** shows the reply as it is written: the provider sends it in small pieces, and the code puts each piece on the screen the moment it arrives.

This step reads a Messages API reply as a stream. The pieces arrive as **server-sent events**: a standard way for a server to send a series of messages over one HTTP response, each one a few lines of text. The Anthropic SDK reads those lines and gives your code one typed event at a time. Your code shows the text at once, and keeps everything else (the stop reason, the tokens, a tool's input) for the end, because none of it is final until the stream is.

## Theory

**One request, many events.** `client.messages.create(..., stream=True)` sends step 1.1's request with `"stream": true`, and returns an iterator of events instead of a `Message`. On the wire, each event is an `event:` line, a `data:` line of JSON and a blank line; the given `recorded_client` writes the recordings out exactly so. The SDK's stream type, `RawMessageStreamEvent`, has six kinds (anthropic 2.25.0):

| Event | What it carries | What `read_stream` does |
|---|---|---|
| `message_start` | the message with no content yet, and `usage` so far | keeps the input tokens (the cache counts added, as in step 1.1) and the output tokens so far |
| `content_block_start` | a new block at an `index`: text, or a `tool_use` with its id and name | starts collecting a tool's input |
| `content_block_delta` | a `text_delta` with a piece of text, or an `input_json_delta` with a piece of a tool's input | shows the text at once; adds the JSON to its tool, never shown |
| `content_block_stop` | the block at that `index` is complete | reads the tool's JSON, now whole |
| `message_delta` | the `stop_reason`, and `usage` | keeps the stop reason, and the tokens |
| `message_stop` | the stream is complete | marks it complete |

The order in the recordings is the one the SDK's own reader handles (`lib/streaming/_messages.py`). Whether the API always sends exactly this order is not checked here; `read_stream` does not depend on it beyond reading `message_delta` for the stop reason.

**The tokens come at the end.** `message_start` already has a `usage`, and its `output_tokens` is only what has been written so far: 1 in the recordings. `message_delta` brings the count again, and in the SDK's words its `output_tokens` is "The cumulative number of output tokens which were used": a running total that replaces the earlier one, not a number to add to it. The SDK's own reader says the same: "Usage counts on a message_delta are cumulative totals". The input is three counts, as in step 1.1: `input_tokens`, `cache_creation_input_tokens` and `cache_read_input_tokens`, each a running total of its own in `message_delta`'s usage. Each one `message_delta` gives replaces the same count from `message_start`, one it leaves out keeps the earlier value, and the three are added up at the end: the SDK's own reader overwrites each field in the same way (`lib/streaming/_messages.py`). A reader that replaces the whole input with `message_delta`'s `input_tokens` drops the cached tokens. A reader that keeps `message_start`'s count charges a 400-token reply as 1 token.

**A tool's input arrives in pieces.** For a `tool_use` block, each `input_json_delta` carries a `partial_json` string: `'{"da'`, then `'y": "sun'`, then `'day"}'`. None of them is JSON on its own. The pieces are joined, and read with `json.loads` once `content_block_stop` says the block is complete; they are never shown, because they are not text for anyone to read. Module 3's rules then apply to the input, as to any other.

**Finished means finished.** `finished` is true only when the stream reached `message_stop` and the stop reason is `end_turn`. A reply cut off at `max_tokens` streams like any other, and every piece of it is on the screen before the last event says it is cut off. That is why the text is shown as it arrives but judged only at the end; step 4.4 decides what to save.

**Two events the SDK handles itself.** The stream on the wire can also carry events outside these six:

- **`ping`**, which carries nothing for the reply. The SDK drops it before your code sees it (`_streaming.py`: `if sse.event == "ping": continue`, and `tests/test_sdks.py` checks it). Every recording here has one, and `read_stream` never meets it. A reader still acts only on the event kinds it knows, so that an event it does not know never puts anything on the screen.
- **`error`**, an error reported inside the stream once it has started, such as `overloaded_error` in the recordings. The SDK raises `anthropic.APIStatusError` while the events are read. Its `status_code` is the HTTP status of the stream, 200, because the response had already begun (`tests/test_sdks.py`), and it is not retried. `stream_reply` catches it; what is already on the screen stays there.

## Check questions

```question
id: tokens-at-end
prompt: message_start says output_tokens is 1, and message_delta says 21. How many output tokens is the reply charged for?
options:
  - "1"
  - "21"
  - "22"
answer: "21"
explanation: >-
  The SDK describes message_delta's output_tokens as cumulative: a running total that replaces the earlier count. The
  count in message_start is only what had been written when the stream began.
```

```question
id: tool-json
prompt: A tool's input arrives as three input_json_delta pieces. When does read_stream read it as JSON?
options:
  - After each piece, so the input is ready as soon as possible
  - Once, when content_block_stop says the block is complete
  - Never, because the SDK reads it
answer: Once, when content_block_stop says the block is complete
explanation: >-
  Each piece is a part of a JSON string and is not JSON on its own. The pieces are joined and read once the block is
  complete, and they are never shown on the screen.
```

```question
id: ping
prompt: The API sends a ping event in the middle of a stream. What does read_stream do with it?
options:
  - Shows it as text
  - Nothing, because the Anthropic SDK drops ping events before they reach the code
  - Ends the stream
answer: Nothing, because the Anthropic SDK drops ping events before they reach the code
explanation: >-
  The SDK skips ping events while it reads the stream. read_stream also acts only on the event kinds it knows, so an
  event it does not know never reaches the screen either.
```

```question
id: shown-not-finished
prompt: A reply streams to the screen and then stops with stop_reason max_tokens. What is true?
options:
  - It is a finished draft, because every piece reached the screen
  - Every piece is on the screen, and the reply is still not finished
  - Nothing reached the screen, because the stream failed
answer: Every piece is on the screen, and the reply is still not finished
explanation: >-
  Text is shown as it arrives and judged only at the end. The stop reason comes last, in message_delta, so the code
  learns that a reply was cut off after the screen already shows it. Step 4.4 decides what to save.
```

```question
id: error-event
prompt: In your own words, why does an error event in the stream raise an APIStatusError with status code 200?
answer: >-
  Because the HTTP response had already begun, with status 200, before the error happened. The error arrives as an
  event inside the stream, and the SDK raises it while the events are read, with the stream's own status.
explanation: >-
  A status code describes the start of a response. Once a stream is under way, a failure can only be another event,
  so the code must catch it while it reads, not when it sends the request.
```

## Hands-on

`main.py` holds the settings, `ToolCall`, `Streamed`, `ForAPerson` and `recorded_client`, which writes each recorded stream to the wire as the API would. Read `test_main.py` first, then write two functions:

- `read_stream(events, screen)`, each event read as it arrives: text to the screen, everything else kept for the end;
- `stream_reply(client, text, screen)`, the request with `stream=True`, and an error event caught.

Press **Run tests**. Red at the start is normal. One test passes from the start: it shows that the SDK drops the `ping` in every recording.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/40   # this step's folder: 40 is step 4.1
python main.py
```

It streams three recorded replies, prints what the screen showed piece by piece, and what each stream came to.

## Recap and next

A stream is a series of events: text goes to the screen as it arrives, and the stop reason, the running total of tokens and a tool's whole input come at the end. Finished means `message_stop` with `end_turn`; an error event raises while the events are read. **Next:** step 4.2 reads OpenAI's stream, and puts both providers behind one stream type of our own.
