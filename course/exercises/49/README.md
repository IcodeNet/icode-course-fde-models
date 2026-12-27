# Recap: what we learned

Module 4 shows the draft as it is written: it reads each provider's stream of events, puts both behind one stream type of our own, passes the pieces through a FastAPI service to the front desk's screen, closes the model's stream when the screen goes away, and saves nothing but a finished draft when a stream breaks. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 4.1 · Server-sent events from the Messages API

- **The problem.** A reply of a few sentences takes seconds to write, and a blank screen looks broken.
- **Our approach.** `stream=True` and the SDK's six kinds of event: text shown as it arrives; the stop reason and the running total of tokens from `message_delta`; a tool's input joined from its JSON pieces and read once whole; finished only at `message_stop` with `end_turn`. The SDK drops `ping` and raises on an `error` event.
- **In production?** Yes. Teams log the stop reason and tokens from the end of every stream, the same line as for a reply read whole (Module 5).

### 4.2 · Streaming events from the Responses API

- **The problem.** OpenAI's stream has other events and four ways to end, and its SDK passes an `error` event on without raising.
- **Our approach.** One stream type of our own: `Delta` pieces and exactly one `End`, always last, for both providers. A failed, incomplete or errored stream is never finished, however much text arrived.
- **In production?** Yes. Module 7 makes the two readers adapters behind one interface.

### 4.3 · A stream through a FastAPI service

- **The problem.** The draft goes from the provider to the service to the browser, and a screen can go away in the middle.
- **Our approach.** The async clients, server-sent events with the text as JSON on one line, a disconnect noticed before each piece, and `aclosing` so the provider's stream closes at once, however the relay stops.
- **In production?** Yes, with course 1's service around it: sign-in for the front desk, a time limit on each stream (Module 5) and a log line when a screen disconnects.

### 4.4 · A stream that breaks

- **The problem.** The connection to the provider can be lost halfway, with half a draft on the screen.
- **Our approach.** Both SDKs raise `APIConnectionError` and send nothing again. The screen keeps what arrived, with a notice; only a finished draft with text is saved; the message goes to a person with how far it got.
- **In production?** Yes. Teams count broken streams per provider, so a provider that breaks often shows up in numbers, and Module 5 decides whether a new request is worth it within the guest's deadline.

## Check questions

```question
id: recap-judged-at-end
prompt: When is a streamed draft judged to be finished?
options:
  - When its first piece reaches the screen
  - At the end of the stream, from the stop reason or the final event
  - When the screen has shown every piece, whatever the stream says
answer: At the end of the stream, from the stop reason or the final event
explanation: >-
  Text is shown as it arrives, and judged at the end. A reply cut off at the limit, or a failed one, has every piece
  on the screen and is still not finished.
```

```question
id: recap-close
prompt: The front desk closes the tab halfway through a draft. What does the service do?
options:
  - Reads the rest of the reply, in case the tab comes back
  - Stops passing pieces on, and closes the provider's stream at once
  - Saves the half it has as a draft
answer: Stops passing pieces on, and closes the provider's stream at once
explanation: >-
  relay asks is_disconnected before each piece, and aclosing closes the pieces, and with them the provider's stream,
  before relay returns.
```

```question
id: recap-saved
prompt: In your own words, why is half a reply never saved as a draft, even though it reached the screen?
answer: >-
  Because on the staff's list a saved draft looks finished, and half a reply can read like an answer until someone
  notices it stops. The screen keeps the text with a notice, and the message goes to a person instead.
explanation: >-
  Showing and saving are different decisions. Showing helps the person waiting; saving makes something that can be
  approved and sent.
```

## Further reading

- [Anthropic streaming messages](https://platform.claude.com/docs/en/build-with-claude/streaming): the events of a Messages API stream
- [OpenAI streaming responses](https://developers.openai.com/api/docs/guides/streaming-responses): the events of a Responses API stream
- [Server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html): the format, in the HTML standard, linked from FastAPI's own `ServerSentEvent`
- [FastAPI](https://fastapi.tiangolo.com/): the framework of course 1's service, with its own `EventSourceResponse`
- [Starlette StreamingResponse](https://www.starlette.io/responses/): the response this module streams with

**Next:** Module 5 decides who retries a model call, and how long a guest waits in all: the SDKs' own retries, which errors are worth another try, pacing by the providers' rate limits, one deadline, a fallback, and one log line per call.
