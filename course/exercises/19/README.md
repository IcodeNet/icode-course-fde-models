# Recap: what we learned

Module 1 makes the same request with both SDKs, reads every part of both replies into one `Reply` of our own, records real replies safely so tests can replay them, and holds a conversation both ways. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 1.1 · The Messages API, piece by piece

- **The problem.** Module 0 read only the `stop_reason` and the text, and never looked at what the request carries. A request built from the whole booking record sends a guest's contact details, card digits and an allergy to the provider, for an answer about breakfast.
- **Our approach.** A request with the least personal data the answer needs: a first name and the room type. A `Reply` of our own from a `Message`: finished only on `end_turn`, the text of every text block, the total input tokens with the cache counts added, and the request id from the `request-id` header. All eight stop reasons have a meaning, and only one is an answer.
- **In production?** Yes. Teams write down which fields of a record may leave their systems, per kind of request, and review it like any other data flow. The request id goes into logs and support tickets instead of the guest's words (Module 5 builds the log line).

### 1.2 · The same request through the Responses API

- **The problem.** OpenAI names the same facts differently, keeps responses by default, puts text in `output_text` whatever the status, and counts cached tokens inside `input_tokens` rather than beside it.
- **Our approach.** `instructions`, `input`, `max_output_tokens` and `store=False` for a one-off draft. The same `Reply`: status first, a refusal treated as not finished, the incomplete reason or the error code named, and the token totals kept to the same meaning as Anthropic's.
- **In production?** Yes, and `store` is a decision to write down: OpenAI's SDK describes a stored response as kept for at least 30 days. Module 7 puts both readers behind one interface of our own, so the rest of the code never sees either provider's types.

### 1.3 · Recorded replies: record once, replay for ever

- **The problem.** Hand-written replies only prove the shapes we thought of. A real exchange carries a key, the provider's ids for the request and the organisation, cookies and the guest's words, and a recording is kept in git for ever. The SDKs also find credentials in more places than two variables.
- **Our approach.** A recorder that keeps no request header, only an allow-list of reply headers, makes every id synthetic and consistent, replaces personal values with stand-ins, and refuses anything shaped like a key. A replayer that answers each request from its own recording, once, and refuses the rest. A report of every credential and setting the SDKs could find, never showing a key or a token, including the base URL and custom headers, which apply even over a key passed in code. Recording is free with Ollama, and paid only by choice.
- **In production?** Yes. Teams keep recordings beside the tests, re-record on purpose when a request changes, and review every new recording in the pull request like code. CI never records; it only replays.

### 1.4 · Conversation state: who keeps the history

- **The problem.** A follow-up such as "And on Monday?" means nothing without the turns before it, and the model keeps nothing between calls.
- **Our approach.** With the Messages API, the code keeps the history and sends it whole, each turn and reply once, with the reply added through `to_param()`. With the Responses API, each turn sends only itself, the instructions again, `store=True` and the previous response's id.
- **In production?** Both are used. The model reads the whole conversation either way, so input tokens grow either way; Module 6 caps them. Which side keeps the copy a conversation continues from, and for how long the provider keeps what it receives, are data decisions for the customer, recorded with their other data rules.

## Check questions

```question
id: recap-one-reply
prompt: Why does the course read both providers' replies into one Reply of its own?
options:
  - Because the SDKs' types cannot be imported in tests
  - So that the rest of the code depends on five facts with one meaning, not on two providers' names for them
  - Because Pydantic cannot read the SDKs' types
answer: So that the rest of the code depends on five facts with one meaning, not on two providers' names for them
explanation: >-
  stop_reason and status, the two token totals and the two request id headers mean the same things under different
  names. Read once, at the edge, they stop leaking into the code. Module 7 makes the same idea an interface.
```

```question
id: recap-recording-safe
prompt: Which of these may a committed recording hold?
options:
  - The authorization header, so a replay looks real
  - The provider's real request id, so a ticket can name it
  - A synthetic request id and the content-type header
answer: A synthetic request id and the content-type header
explanation: >-
  The key never leaves the computer in a recording, and the real request id and organisation headers name the
  account. A synthetic id keeps the shape, so code that reads a request id is still tested.
```

```question
id: recap-store
prompt: In your own words, when does each of steps 1.2 and 1.4 send store, and why differently?
answer: >-
  Step 1.2 sends store=False, because a one-off draft has no reason to be kept on OpenAI's side. Step 1.4 sends
  store=True, because the next turn continues from the stored response through previous_response_id.
explanation: >-
  Leaving store out means true, with responses kept for at least 30 days, so both steps send it on purpose and the
  choice is visible in the code and the tests.
```

## Further reading

- [Anthropic SDK for Python](https://github.com/anthropics/anthropic-sdk-python): the client, its credential order and the `Message` and `StopReason` types
- [OpenAI SDK for Python](https://github.com/openai/openai-python): the Responses API, `output_text` and the `Response` type
- [httpx2](https://github.com/pydantic/httpx2): `MockTransport` and `BaseTransport`, which the replayer and the recorder build on
- [Ollama](https://ollama.com/download) and its [Anthropic compatibility](https://docs.ollama.com/api/anthropic-compatibility) and [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility) pages, for recording real replies for free

**Next:** Module 2 makes the API itself keep each answer to a schema from a Pydantic class, with both SDKs, and handles the replies that still do not.
