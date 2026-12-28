# The draft streamed to the staff screen

## Concept

Steps 8.1 to 8.4 return an outcome to a test: a draft, or a reason to hand the message over. Nobody at the front desk sees it, and nobody decides anything. The brief says that a member of staff approves, edits or rejects every draft, and that nothing is ever sent by the assistant. This step builds that screen's side of the service: the draft streams to the screen as it is written, as in Module 4, and waits there for a person.

## Theory

**What the screen receives.** `relay` turns one guest message into server-sent events (step 4.3's `sse`):

- `delta`, `{"text": ...}`: a piece of the draft, as it arrives;
- `ready`, `{"id": ..., "citations": [...]}`: the whole draft passed every check, and is waiting for a person;
- `handed_over`, `{"reason": ...}`: a person answers this message. It is the only event when a check before the model stops it, and the last one when a check after the draft does.

**Streamed, then checked.** The checks of steps 8.3 and 8.4 need the whole draft: a citation in the last sentence, or a rule word in the middle. So the pieces reach the screen before the checks have run. The screen shows them as "being written", and the `ready` event is what turns on the buttons. When the checks fail at the end, `handed_over` tells the screen to replace what it showed with the reason, and no draft is stored. The demo makes the other choice: it shows nothing until the checks pass. Streaming saves the member of staff the wait; showing nothing first saves them reading text that is then taken away. Either is defensible; what is not is a draft that can be approved before its checks have passed.

**A broken stream leaves nothing to approve.** Step 4.4 keeps the half of a reply that arrived, with a notice. Here the half is never offered for approval: a `DeskError` in the middle of the stream is a `handed_over` event, and nothing is stored, because a half-written answer to a guest is not a draft.

**The adapters, one more time.** `stream_with_tool` (given) runs step 8.3's look-up round without streaming, because the code needs the tool calls whole, and streams only the request that writes the draft (steps 4.1 and 4.2). The checks before the model (`before_model`) and after the draft (`after_draft`) are step 8.4's, given as two functions.

**A person decides.** `decide` records one decision on a pending draft:

- **approve**: the draft as written is approved;
- **edit**: the person's own text is approved, and the review says it was edited; the checks do not run on it again, because a person wrote it;
- **reject**: nobody uses the draft.

A draft is decided once: a second decision is refused with 409 Conflict, so two members of staff cannot both act on it. The routes run in Starlette's thread pool, so two decisions on one draft can arrive at the same moment; `decide` holds `reviews.lock` (given, a `threading.Lock`) from reading the draft to logging the decision, so only one of them can pass the "pending" check, and the other gets the 409. Two streams can finish at the same moment too, so `relay` holds the same lock from taking a draft's id with `next_id` to storing the draft, and lets it go before the "ready" event: otherwise both could take `draft-0001`, and the second would overwrite the first. An edit with no text is refused with 422 Unprocessable Content, and an unknown id with 404 Not Found.

**Approved is not sent.** No route sends anything to a guest, and the tests check that the service has none. "Approved" means a person may copy the reply into the hotel's own email or messaging system, as in the demo's human-approval rule ([README](https://github.com/IcodeNet/icode-hotel-guest-assistant#the-human-approval-rule)). The decision log keeps the id, the decision and the passage ids only, never the guest's words, the draft or the edit, as the demo's log does. The reviews live in memory here; a real service keeps them in its database, as course 1's capstone keeps its jobs.

**The service.** `make_app` (given) serves `POST /drafts/stream`, `GET /drafts/{id}` and `POST /drafts/{id}/decision`. Its routes are plain functions, so Starlette runs them in its thread pool, and the tests drive the app with FastAPI's `TestClient`. Step 4.3's async route, which notices a screen that goes away and closes the provider's stream, is the shape a route takes once the model calls are async, as they are in step 8.6.

## Check questions

```question
id: ready-event
prompt: The screen has shown every piece of a draft. When may a member of staff approve it?
options:
  - As soon as the last delta arrives
  - Only after the ready event, which comes once the whole draft has passed its checks
  - After the model's message_stop event
answer: Only after the ready event, which comes once the whole draft has passed its checks
explanation: >-
  The checks need the whole text. The ready event carries the id that decide needs; a draft that fails its checks
  never gets one.
```

```question
id: broken-half
prompt: A stream breaks after "The pool opens". What does the screen get?
options:
  - The half draft, ready to approve, with a notice
  - A handed_over event saying the model could not answer, and nothing stored
  - Nothing at all
answer: A handed_over event saying the model could not answer, and nothing stored
explanation: >-
  Half an answer is not a draft. The guest's message goes to a person, who starts from the guest's words.
```

```question
id: twice
prompt: Why is a second decision on the same draft refused with 409 Conflict?
options:
  - Because the draft has been sent
  - So that two members of staff cannot both act on one message, one approving and one rejecting it
  - Because the decision log is full
answer: So that two members of staff cannot both act on one message, one approving and one rejecting it
explanation: >-
  The first decision stands. A screen that sees 409 shows the draft as it now is, decided by someone else.
```

```question
id: approved-not-sent
prompt: In your own words, why does the service have no route that sends a reply?
answer: >-
  Because the brief says nothing is ever sent by the assistant. A person approves the reply and copies it into the
  hotel's own system, so a bug, an injection or a wrong check in the assistant can never reach a guest on its own.
explanation: >-
  The safest code for sending is code that does not exist. The test that the app has no such route keeps it that way.
```

## Hands-on

`main.py` holds the whole assistant of step 8.4, the adapters with `stream_with_tool`, `before_model`, `after_draft`, `Review`, `Reviews` and the service. Read `test_main.py` first, then write two functions:

- `relay(text, note, desk, pack, reviews)`: the events for one guest message, with each draft stored under `reviews.lock`;
- `decide(reviews, review_id, decision, edited)`: a person's decision, made under `reviews.lock` and logged with no guest text.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/84   # this step's folder: 84 is step 8.5
python main.py
```

It prints the events of each recorded scenario on both providers, then approves the first draft and shows the decision log.

## Recap and next

The draft streams to the screen, is checked whole, and waits for a person; a broken stream or a failed check leaves nothing to approve; each draft is decided once; nothing is ever sent. **Next:** step 8.6 puts Modules 5 and 6's limits in one place, on the async clients.
