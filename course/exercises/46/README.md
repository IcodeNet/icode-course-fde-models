# A stream that breaks

## Concept

Step 4.3 handles a screen that goes away. The other end can go too: the connection to the provider can be lost halfway through a draft, and some of it is already on the front desk's screen. Two questions follow, and the code has to answer them before it happens. What does the screen show, so that the member of staff knows the draft will not be finished? And what is saved, so that half a reply never becomes a draft that someone approves by mistake?

This step answers them for both SDKs. The text that arrived stays on the screen, with a notice under it that the draft was cut off and nothing was saved. Only a finished draft is ever saved; a broken stream saves nothing, and goes to a person with a reason that says how far it got.

## Theory

**What the SDKs do.** When the connection is lost while the events are read, both SDKs raise their `APIConnectionError`: `anthropic.APIConnectionError` and `openai.APIConnectionError`. Neither sends the request again, even with their default of two retries left on, because the stream had already begun: `tests/test_sdks.py` shows it for anthropic 2.25.0 and openai 3.76.1, and this step's recorded clients keep the default retries on to show it again. The same test file shows the other case: an error before the response begins is retried, three requests in all. So a stream that breaks is the code's to handle, once, with no second attempt behind it.

**What the screen shows.** The pieces already on the screen stay there, because the member of staff may have started reading. `NOTICE` goes under them: "This draft was cut off. Nothing has been saved; please answer the guest yourself." The same notice follows a stream that ended without finishing (step 4.2's `End` with `finished` false, such as a reply cut off at `max_tokens`, a failed response, or an Anthropic error event such as `overloaded_error`, which the given reader turns into an `End`) and a finished stream with no text, or only spaces, in it.

**What is saved.** `stream_draft` adds a `Draft` to `drafts` only for a finished stream with text in it, and the draft is the whole text, every piece joined. Everything else saves nothing:

| How the stream ended | Screen | Saved | Answer |
|---|---|---|---|
| finished, with text | every piece | `Draft(the whole text)` | the `Draft` |
| finished, no text or only spaces | the notice | nothing | "the reply holds no draft" |
| an `End` that is not finished | the pieces, then the notice | nothing | "the reply did not finish: ..." |
| the connection lost | the pieces, then the notice | nothing | "the stream broke after <n> characters" (31 in the recording) |

The reason gives how much arrived, never the text itself, as every reason in this course does. A saved draft is an item for staff, never a message to the guest: a member of staff approves, edits or rejects it, and the capstone will also run the plain-code hand-over rules on it (step 8.2), as step 3.3's `check_draft` does; this step does not. Half a reply saved as a draft is the mistake to avoid: on the staff's list it looks like any other draft, and "Hello Ada, breakfast on Sunday" reads as an answer until someone notices it stops.

**Why not try again?** A second request is a new reply, not the rest of the first one: it can say something different, and the screen already shows the first. Whether to retry, and within what deadline, is Module 5's decision for the whole answer; here the stream that broke goes to a person.

## Check questions

```question
id: no-resend
prompt: A stream from either SDK loses its connection after two text deltas, with the SDK's default retries on. How many requests are sent?
options:
  - "1"
  - "3, the first and two retries"
  - "2, because the SDK resumes the stream"
answer: "1"
explanation: >-
  The stream had already begun, so neither SDK sends the request again; it raises APIConnectionError while the events
  are read (tests/test_sdks.py shows it for both).
```

```question
id: what-saved
prompt: Half of a draft reached the screen before the connection was lost. What is saved?
options:
  - The half that arrived, as a draft, so nothing is lost
  - Nothing, because only a finished draft is ever saved
  - The half that arrived, marked as finished
answer: Nothing, because only a finished draft is ever saved
explanation: >-
  On the staff's list, half a reply looks like any other draft and can be approved by mistake. The text stays on the
  screen with a notice, and the message goes to a person.
```

```question
id: screen-keeps
prompt: Why does the screen keep the pieces that arrived instead of clearing them?
options:
  - Because they cannot be removed
  - Because the member of staff may already be reading them, and the notice under them says the draft was cut off
  - Because they are saved as a draft
answer: Because the member of staff may already be reading them, and the notice under them says the draft was cut off
explanation: >-
  Text that disappears without a word is confusing. Keeping it, with a clear notice, tells the person what happened
  and what to do.
```

```question
id: reason-count
prompt: Why does the reason say "the stream broke after 31 characters" instead of quoting the text?
options:
  - Because the text is too long
  - Because reasons go into logs and onto screens, and never repeat the guest's or the draft's words
  - Because the SDK does not keep the text
answer: Because reasons go into logs and onto screens, and never repeat the guest's or the draft's words
explanation: >-
  How far the stream got is useful and safe to record. The words themselves can hold a guest's name or booking.
```

```question
id: why-not-retry
prompt: In your own words, why does stream_draft not send the request again when the stream breaks?
answer: >-
  Because a second request gives a new reply, not the rest of the first; it can say something different from what
  the screen already shows. Whether to retry, and within what deadline, is a decision for the whole answer, which
  Module 5 makes.
explanation: >-
  Retrying inside the stream reader would hide a failure and could show two different drafts. Here, the person takes
  over.
```

## Hands-on

`main.py` holds the settings, `Delta`, `End`, `Draft`, `ForAPerson`, `NOTICE`, the recorded clients (some of whose streams break on purpose, with the SDKs' default retries on), and both providers' readers from step 4.2. Read `test_main.py` first, then write one function:

- `stream_draft(pieces, screen, drafts)`, the pieces on the screen as they arrive, a finished draft saved, and everything else, a broken connection included, shown with the notice and never saved.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/46   # this step's folder: 46 is step 4.4
python main.py
```

It streams one draft from each provider that breaks halfway, and prints what the screen showed, what was saved, and how many requests were sent.

## Recap and next

When a stream breaks, both SDKs raise `APIConnectionError` and send nothing again. The screen keeps what arrived, with a notice; only a finished draft with text in it is ever saved; and the message goes to a person with a reason that says how far it got. **Next:** the recap goes back over Module 4, and Module 5 decides who retries a model call, and how long a guest waits in all.
