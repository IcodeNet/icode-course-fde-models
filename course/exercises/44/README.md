# A stream through a FastAPI service

## Concept

Steps 4.1 and 4.2 read a stream in a script. At the hotel, the draft appears on the front desk's screen, a page in a browser, and the model is called by the hotel's service, not by the browser: the key stays on the server, and the service applies the hotel's rules. So the stream has two legs: from the provider to the service, and from the service to the screen. Course 1's [Module 5](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/50/README.md) builds that kind of async FastAPI service; this step adds one route to it, shown on its own.

Two things change. The service handles many screens at once, so it uses the SDKs' **async clients**, `AsyncAnthropic` and `AsyncOpenAI`, which wait for the network without holding up everyone else. And a screen can go away in the middle of a draft: the member of staff closes the tab, or moves on. When that happens, the service must stop passing the draft on, and close the model's stream at once, instead of reading a reply nobody will see.

## Theory

**The async clients, faked the same way.** `AsyncAnthropic` and `AsyncOpenAI` take an `httpx2.AsyncClient`, and `httpx2.MockTransport` plays the provider for it, as it does for the sync clients. `await client.messages.create(..., stream=True)` gives an async stream, read with `async for`. The given `RecordedBody` sends one recorded event at a time and keeps count on a `Wire`: how many events were read, and whether the connection was closed.

**The pieces, from either provider.** The given `anthropic_pieces` and `openai_pieces` are step 4.2's readers, written for the async clients: every ending keeps its reason and its token counts, and an Anthropic error event becomes one `End` that is not finished. Each opens the provider's stream with `async with stream:`, which closes it however the reader ends (the SDK's `__aexit__` closes the response; `tests/test_sdks.py` checks it). Each is an async generator, so it can also be closed from outside, before it has finished.

**To the screen, as server-sent events.** The service sends the draft to the browser in the same format the providers use. The route takes a POST, and a browser's built-in `EventSource` can only send GET, so the screen reads the stream with `fetch` and reads each event as it arrives. `sse(event, data)` writes one event: an `event:` line, one `data:` line of JSON and a blank line. The JSON matters: `json.dumps` writes a line break in the text as `\n`, so a draft with two lines stays one `data:` line, and the screen never mistakes the second line for a new field. `relay` turns each `Delta` into a `delta` event and the `End` into an `end` event, so the screen knows how the draft ended (step 4.2). FastAPI 0.168.5 also has its own `EventSourceResponse` for this (`fastapi/sse.py`); this step writes the lines itself, with a small subclass of Starlette's `StreamingResponse` (below), so that every byte the screen receives is in your code.

**When the screen goes away.** `make_app` passes Starlette's `request.is_disconnected` to `relay`, which asks it before each piece. When it says the screen has gone, `relay` stops at once. Stopping is not enough on its own:

- **Close the pieces, now.** `relay` holds the provider's stream open through the pieces it reads. `async with aclosing(pieces):` closes them however `relay` stops, at the end, on an error or on a disconnect, and closing them runs their `async with stream`, which closes the provider's connection. Without it, an async generator that is simply dropped is closed only later, when Python's event loop gets round to it. The tests check the connection straight after `relay` returns, before anything else is awaited, so a stream left to be tidied up later fails them.
- **Read nothing more.** After a disconnect, and after the `End`, `relay` reads no more pieces, so the provider's stream is not read for a screen that has gone.
- **A send that fails.** The screen's connection can also fail while the service is sending an event to it. In starlette 1.11.2, `StreamingResponse` then leaves its loop over the body without closing it, so `relay`, and the provider's stream inside it, would wait for Python to tidy up. The given `ClosingStreamingResponse` closes the body however the response ends, which closes `relay` and, through `aclosing`, the provider's stream.

The tests cover each path apart: `relay` is called directly with an `is_disconnected` that says the screen has gone, the whole app is called with a `send` that fails after the first event, and the app is called normally through `httpx.ASGITransport`.

How much of the reply the provider had already written when the connection closed, and whether it is charged for it, is the provider's to say; Module 6 counts tokens from what the code receives.

**What the service refuses.** The route takes a `DraftRequest` with one field, `text`, of 1 to 2,000 characters, with Module 2's strict rules. A request that does not fit gets FastAPI's 422 answer before any model is called (one test, which passes from the start, checks it).

## Check questions

```question
id: why-service
prompt: Why does the model's stream go through the hotel's service instead of straight from the provider to the browser?
options:
  - Because browsers cannot read server-sent events
  - So that the key stays on the server and the hotel's code applies its rules to every draft
  - Because the async clients only run in FastAPI
answer: So that the key stays on the server and the hotel's code applies its rules to every draft
explanation: >-
  A browser that called the provider would need the key. The service holds the key, calls the model, and decides what
  reaches the screen.
```

```question
id: json-line-break
prompt: A draft's text has a line break in it. Why is each delta sent as JSON on one data line?
options:
  - Because server-sent events cannot carry text
  - Because json.dumps writes the line break as \n, so the text stays on one data line and the screen reads it as one piece
  - Because JSON is shorter than text
answer: Because json.dumps writes the line break as \n, so the text stays on one data line and the screen reads it as one piece
explanation: >-
  In the server-sent events format, a line break ends a field. Raw text with a line break would be read as a broken
  event; the JSON keeps it inside the string.
```

```question
id: aclosing
prompt: The screen goes away after the first delta. What makes the provider's connection close at once?
options:
  - The browser closing the tab closes the provider's stream by itself
  - relay stops, and aclosing closes the pieces, whose async with stream closes the provider's connection
  - Python's garbage collector, a moment later
answer: relay stops, and aclosing closes the pieces, whose async with stream closes the provider's connection
explanation: >-
  The browser can only close its own connection to the service. The service must close its own connection to the
  provider; aclosing does it at once, instead of whenever Python next tidies up.
```

```question
id: async-why
prompt: Why does the service use AsyncAnthropic and AsyncOpenAI instead of the sync clients?
options:
  - Because the sync clients cannot stream
  - So that while one draft waits for the network, the service can go on serving other screens
  - Because FastAPI refuses sync code
answer: So that while one draft waits for the network, the service can go on serving other screens
explanation: >-
  A stream spends most of its time waiting for the next piece. With async clients, that waiting does not hold up the
  other requests the service is handling.
```

```question
id: read-nothing-more
prompt: In your own words, why should relay ask is_disconnected before each piece, rather than only once at the start?
answer: >-
  Because the screen can go away at any moment during the draft. Asking before each piece lets the service stop, and
  close the provider's stream, as soon as nobody is reading, instead of reading the rest of a reply for nobody.
explanation: >-
  A long draft is many pieces over many seconds; a check at the start says nothing about the end.
```

## Hands-on

`main.py` holds the settings, `Delta`, `End`, `Wire`, the recorded async clients, `anthropic_pieces`, `openai_pieces`, `DraftRequest` and `make_app`. Read `test_main.py` first, then write two functions:

- `sse(event, data)`, one server-sent event, with its data as JSON on one line;
- `relay(pieces, is_disconnected)`, each piece passed on as an event, a disconnect noticed before each one, and the pieces always closed.

Press **Run tests**. Red at the start is normal. One test passes from the start: the service refuses a request that is not a draft request, through FastAPI's own validation. The starter also prints a few warnings that a coroutine was never awaited: the unwritten `relay` raises before it reads the pieces it is given, and the warnings go once `relay` works.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/44   # this step's folder: 44 is step 4.3
python main.py
```

It prints the events the screen would receive for one draft, and shows that the provider's stream was read to the end and closed.

## Recap and next

The service calls the model with an async client and passes each piece to the screen as a server-sent event, with the text as JSON on one line. When the screen goes away, it stops at once and closes the provider's stream before it returns. **Next:** step 4.4 deals with a stream that breaks on the provider's side: what the screen shows, and what is saved.
