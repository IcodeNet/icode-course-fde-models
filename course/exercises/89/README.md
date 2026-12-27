# Recap: what we learned

Module 8 builds the Acme Riverside Hotel's guest message assistant, the first version of Hotels 1, the guest message assistant of iCode's hotels portfolio. Its first two steps set what the assistant must do before it answers anything: a brief and a release bar written as tests, and hand-over rules in plain code in front of the model. This recap goes back over each step: the problem, our approach, and whether production works the same way.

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

**In the rest of the module.** Its other steps are set out in [the course plan](https://github.com/IcodeNet/icode-course-fde-models/blob/main/docs/course-plan.md#module-8--capstone-advanced-the-acme-hotels-guest-message-assistant): a pack look-up tool with citations checked against what it returned, guest text and tool results kept as data, the draft streamed to the staff screen for approval, the limits of Modules 5 and 6 in one place, a regression set of about a hundred recorded conversations, and the delivery and handover.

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

## Further reading

- The [Hotels 1 demo](https://github.com/IcodeNet/icode-hotel-guest-assistant), whose rules this capstone keeps: its `README.md` for the pipeline and `hotel_assistant/rules.py` for the hand-over terms.
- Step 3.3 of this course, on tool input and tool results as untrusted data, which a later step of this module applies to the whole assistant.
- [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), course 1, whose capstone service this module builds on.
