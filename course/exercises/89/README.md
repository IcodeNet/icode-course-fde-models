# Recap: what we learned

Module 8 builds the Acme Riverside Hotel's guest message assistant, the first version of Hotels 1, the guest message assistant of iCode's hotels portfolio. It starts with what the assistant must do before it answers anything, a brief and a release bar written as tests and hand-over rules in plain code, and ends with an assistant the hotel's own team can run: a look-up tool, untrusted text kept as data, a screen where a person decides, every limit in one place, a regression set and a handover. This recap goes back over each step: the problem, our approach, and whether production works the same way.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 8.1 · The brief and the contract

- **The problem.** Nothing said what the hotel needs from the assistant, or how anyone would know it is ready.
- **Our approach.** The front desk's brief in its own words; the information pack as passages with ids; a citation rule in plain code, so a draft that cites nothing, or cites a passage that does not exist, goes to a person; and a release bar of invented messages, each with the outcome it must have, checked by `release_failures`.
- **In production?** Yes. The release bar is agreed with the customer and grows with every incident; the drafts it runs on come from the assistant itself, recorded.

### 8.2 · Hand-over rules in code, then triage

- **The problem.** A well-cited draft can still be the wrong answer: a refund, a complaint or a medical need is for a person to decide.
- **Our approach.** Word lists for each sensitive topic, matched on normalised text with word boundaries, run before any call and again on a draft that cites the pack; a rule for places outside the hotel that needs no list of places; the model's triage behind the rules, on both providers through step 7.1's interface, able to add a hand-over and never to remove one.
- **In production?** Yes, with the hotel's own team owning the word lists, and a test for every term they change.

### 8.3 · Finding the answer with a tool

- **The problem.** The whole pack in the instructions is paid for on every call, and a draft may cite any passage, even one it never needed.
- **Our approach.** A look-up tool in plain code, offered in one bounded round on both providers; its result marked as data with `<` escaped; every citation held to the passages the look-up returned in this conversation.
- **In production?** The shape, yes. A real pack outgrows word matching, and search by meaning takes its place behind the same tool.

### 8.4 · Guest text and tool results are data, not instructions

- **The problem.** The guest's message, the booking note and a passage can each tell the model to ignore its rules, and an obeying draft can pass every check on a draft.
- **Our approach.** All three marked as data; instructions found in code, before any call for the message and the note, and in every passage the model read; the hand-over decision kept in code.
- **In production?** Yes, with the phrase list as one check among several: the rules, the citation check, a tool that only reads, and a person approving every draft are the defence.

### 8.5 · The draft streamed to the staff screen

- **The problem.** Nobody saw the drafts, and nobody decided anything.
- **Our approach.** Server-sent events to the screen; a draft offered only once the whole of it passes its checks; approve, edit or reject, once each, logged without guest text; no route that sends.
- **In production?** Yes, with the reviews in the service's database and each person signed in, so the log says who decided.

### 8.6 · Limits in one place

- **The problem.** Each limit of Modules 5 and 6 lived in its own step, with its own constants.
- **Our approach.** One settings class; the async clients; each call sized at its own model's price, inside one deadline, with one log line, and its real cost in the ledger.
- **In production?** Yes, with the input counted (step 6.1) where an estimate proves too low, and the ledger in the database.

### 8.7 · A regression set of recorded conversations

- **The problem.** Nothing showed that every rule still held together after the next change.
- **Our approach.** 104 recorded conversations, each with its expected outcome and reason, at least ten for each hand-over topic, replayed through both SDKs in CI, with hand-over cases that carry a polite draft so a missed rule is seen.
- **In production?** Yes, and it grows with every incident. Whether a new prompt or model writes worse drafts needs real replies, scored, which a recorded set cannot show.

### 8.8 · Delivery and handover

- **The problem.** The customer's team has to run, change and trust the assistant after you have gone.
- **Our approach.** A pre-flight check of the pack, the prices, the settings and the set; a CI workflow with no key; a handover note whose settings table the code keeps in step, with its known limits said plainly.
- **In production?** Yes, as course 1's step 6.8 delivers its service.

## Check questions

```question
id: recap-checkable
prompt: Why does the assistant's release bar rest on citations rather than on whether a draft is true?
options:
  - Because citations are shorter
  - Because code can check that a cited passage exists, and a person can read it beside the draft; whether a sentence is true is not something code can decide
  - Because the model always tells the truth when it cites
answer: Because code can check that a cited passage exists, and a person can read it beside the draft; whether a sentence is true is not something code can decide
explanation: >-
  The rule turns "answer from the pack" into something a test can hold, and leaves the judgement of the words to the
  member of staff who approves the draft.
```

```question
id: recap-order
prompt: Which runs first for every guest message?
options:
  - The model's triage
  - The hand-over rules, in plain code
  - The draft
answer: The hand-over rules, in plain code
explanation: >-
  A message a rule matches never reaches a model. The triage runs only on what the rules let through, and can only
  add a hand-over.
```

```question
id: recap-both-providers
prompt: In your own words, what does Module 7's interface give the capstone?
answer: >-
  The assistant's code takes a DeskModel and catches DeskError, so the same answer function, and the same tests, run
  on Anthropic and on OpenAI without a line that names either.
explanation: >-
  Module 8 is where the interface pays for itself: every test of step 8.2's `answer` runs on both providers. Step 8.1's tests call no provider at all: they check the citation rule and the release bar on invented drafts.
```

```question
id: recap-approved
prompt: What does "approved" mean for a draft on the staff screen?
options:
  - The assistant sends it to the guest
  - A person may copy it into the hotel's own system; the service never sends anything
  - The model checked it again
answer: A person may copy it into the hotel's own system; the service never sends anything
explanation: >-
  The service has no route that sends. A person decides, once, and the log records the decision without guest text.
```

```question
id: recap-replay
prompt: In your own words, what does the regression set prove, and what does it not?
answer: >-
  It proves that the code around the model keeps every rule on a hundred recorded conversations, on both providers,
  after each change. It does not show whether a new prompt or model writes better or worse drafts, which needs real
  replies, scored.
explanation: >-
  Recorded replies test the code; real replies test the prompt and the model.
```

## Further reading

- The [Hotels 1 demo](https://github.com/IcodeNet/icode-hotel-guest-assistant), whose rules this capstone keeps: its `README.md` for the pipeline and `hotel_assistant/rules.py` for the hand-over terms.
- Step 3.3 of this course, on tool input and tool results as untrusted data, which step 8.4 applies to the whole assistant.
- OWASP's [LLM01:2025 Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/), the risk step 8.4 defends against.
- [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), course 1, whose capstone service and delivery (its step 6.8) this module builds on.
