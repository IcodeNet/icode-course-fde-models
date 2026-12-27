# Streaming events from the Responses API

## Concept

Step 4.1 reads a stream from Anthropic's Messages API. OpenAI's Responses API streams too, with other events and other ways to end: a stream can complete, end incomplete, fail, or carry an error event. Module 1 put both providers' replies behind one `Reply` of our own; the front desk's screen needs the same for streams, so that the code which shows a draft does not care who wrote it.

This step reads a Responses API stream into **one stream type of our own**: a series of `Delta` pieces, each with some text, and exactly one `End` that says whether the draft is finished, why it stopped, and the tokens. The given `pieces_from_messages` does the same for the Messages API, with step 4.1's rules. You write the reader for OpenAI, and `show`, which puts any provider's pieces on the screen.

## Theory

**The events.** `client.responses.create(..., stream=True)` returns an iterator of `ResponseStreamEvent` in openai 3.76.1, a union of many event types. Five matter for a draft, each described in the SDK's own types:

| Event | The SDK's description | Our piece |
|---|---|---|
| `response.output_text.delta` | "Emitted when there is an additional text delta." | `Delta(event.delta)` |
| `response.completed` | "Emitted when the model response is complete." | `End(True, "completed", tokens)` |
| `response.incomplete` | "An event that is emitted when a response finishes as incomplete." | `End(False, "incomplete: <reason>", tokens)` |
| `response.failed` | "An event that is emitted when a response fails." | `End(False, "failed: <code>", tokens)` |
| `error` | "Emitted when an error occurs." | `End(False, "error: <code>", 0, 0)` |

`response.completed`, `response.incomplete` and `response.failed` carry the response itself, with its `usage`, its `incomplete_details` and its `error`, as step 1.2 reads them. The `error` event carries no response: only its own `code`, so its `End` has no token counts. Every other event, such as `response.created` at the start, is ignored here.

**The error event is not raised.** Step 4.1's Anthropic SDK raises on an error event. The OpenAI SDK passes a Responses API `error` event on like any other event (`tests/test_sdks.py` checks it), so a reader that waits for an exception, or reads only the three lifecycle events, would show half a draft and wait for an end that never comes. `pieces_from_responses` ends with `End(False, "error: ...")` instead.

**Exactly one End, always last.** Each reader stops at its first End, and a stream that runs out with no final event at all still ends with `End(False, "the stream ended without a final event", 0, 0)`. So the code that shows a draft always learns how it ended, whichever provider sent it and however it went wrong. `show` puts each `Delta` on the screen and returns the `End`; it never reads past it.

**The same for an Anthropic error event.** Step 4.1's SDK raises `APIStatusError` on an error event while the events are read. The given `pieces_from_messages` catches it and gives one `End` that is not finished, such as `error: overloaded_error`, with the token counts so far, so the Anthropic side keeps the same promise: exactly one `End`, always last, and nothing sent again.

**What stays different.** `stopped_because` keeps each provider's own word (`end_turn` from Anthropic, `completed` from OpenAI), as `Reply` does in step 1.2; `finished` has one meaning for both. A failed stream is the case to watch: its text is on the screen, and the `End` must say `finished` is false, however much text arrived.

## Check questions

```question
id: error-event-openai
prompt: A Responses API stream carries an error event halfway. What does the OpenAI SDK do with it?
options:
  - It raises an APIStatusError, as the Anthropic SDK does
  - It passes it on as an event of type "error", like any other event
  - It drops it, as it drops a ping
answer: It passes it on as an event of type "error", like any other event
explanation: >-
  The OpenAI SDK raises only for some kinds of error data; a Responses API error event reaches your code as an event.
  The reader must turn it into an End that is not finished.
```

```question
id: failed-not-complete
prompt: A stream sends two text deltas and then response.failed. What is the End?
options:
  - finished is true, because text arrived
  - finished is false, and stopped_because names the failure's code
  - There is no End, because the stream failed
answer: finished is false, and stopped_because names the failure's code
explanation: >-
  The text is already on the screen, and the draft is still not finished. Every stream of our own ends with exactly
  one End, and only a completed stream is finished.
```

```question
id: one-type
prompt: Why put both providers' streams behind one stream type of our own?
options:
  - Because the SDKs' event types cannot be imported together
  - So that the code that shows and saves a draft depends on Delta and End, not on two providers' event names
  - Because OpenAI's events are slower
answer: So that the code that shows and saves a draft depends on Delta and End, not on two providers' event names
explanation: >-
  The same idea as step 1.1's Reply: read each provider once, at the edge. Module 7 makes it an interface.
```

```question
id: no-final-event
prompt: A stream runs out after its text deltas, with no final event. What does pieces_from_responses give last?
options:
  - Nothing more, so the caller decides
  - End(False, "the stream ended without a final event", 0, 0)
  - End(True, "completed", 0, 0)
answer: End(False, "the stream ended without a final event", 0, 0)
explanation: >-
  Exactly one End comes last, always. A stream that ends with no word on how it ended is not finished.
```

```question
id: show-after-end
prompt: In your own words, why does show stop at the first End instead of reading every piece?
answer: >-
  Because the End says how the draft ended, and nothing after it belongs to the draft. Reading on would put more text
  on the screen after the code has decided what the draft is, or wait on a stream that is already over.
explanation: >-
  One End, read once, keeps the screen and the decision about the draft in step with each other.
```

## Hands-on

`main.py` holds the settings, `Delta`, `End`, the recorded clients for both providers, and `pieces_from_messages`. Read `test_main.py` first, then write two functions:

- `pieces_from_responses(events)`, each text delta as a `Delta`, then exactly one `End`;
- `show(pieces, screen)`, the deltas on the screen, and the `End` returned.

Press **Run tests**. Red at the start is normal. One test passes from the start: it checks the given `pieces_from_messages` on an Anthropic stream with an error event.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/42   # this step's folder: 42 is step 4.2
python main.py
```

It shows the same draft from both providers, and a stream that fails halfway.

## Recap and next

A Responses API stream is text deltas, then one of four ways to end; the SDK raises on none of them. One stream type of our own, `Delta` pieces and exactly one `End`, shows both providers the same way. **Next:** step 4.3 passes the pieces through a FastAPI service to the front desk's screen, and closes the model's stream when the screen goes away.
