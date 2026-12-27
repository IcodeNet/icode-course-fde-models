# A regression set of recorded conversations

## Concept

Step 8.1's release bar holds eight messages. Every later step of this module added a rule, a check or a limit, and each was tested on the handful of messages its own step needed. Nothing yet shows that all of them still hold together, for the whole range of messages a front desk receives, after the next change to a word list, a check or an adapter. The Hotels 1 demo answers that with an evaluation set of invented messages, each with its expected outcome ([`eval/cases.jsonl`](https://github.com/IcodeNet/icode-hotel-guest-assistant/blob/main/eval/cases.jsonl)). This step builds the capstone's: 104 recorded conversations, replayed through step 8.4's assistant (the hand-over rules, the triage, the look-up and the checks on untrusted text) on both providers, on every change. Step 8.5's staff screen and step 8.6's limits are tested in their own steps, not in this replay.

## Theory

**A case is a recorded conversation.** Each line of `cases.jsonl` is a `Case`: the guest's message and booking note, the outcome the release bar expects (a draft that cites these passages, or a person, with the topic that sends it there), and what the model said: the triage's intent, the look-up's query and the draft. `conversation_desk` (given) turns those three into replies in each provider's own shape and plays them through the real SDK and step 8.3's adapter. The cases are invented, written by hand, in English. The demo's set also holds Greek messages; this course's rules and pack are English only, so Greek is left out.

**What the set holds.** 104 cases: 24 that the pack answers, ten for each of the six hand-over topics of `HANDOVER`, six for places outside the hotel, six with an instruction to the assistant in the message or the note, six that the pack cannot answer and two complaints that only the triage finds. "Can I charge my phone in the room?" is among the payment cases, as the demo's cautious rules want.

**Hand-over cases carry a draft too.** A refund case never reaches a model: the rules stop it first. Its recorded conversation still has a draft, `POLITE`, which cites `RECEPTION-01` and holds no rule word. That is on purpose. If a change to the code let a refund through, nothing after the draft would stop that polite, cited reply, and the replay would report "drafted, expected a person". A hand-over case with no draft to give would hide exactly the failure that matters most.

**Replaying it.** `replay` answers every case on every provider and returns one line per miss: a draft where a person was expected, a hand-over for another reason (a medical message handed over as a legal threat is right by luck), a hand-over where a draft was expected, a missing citation, or an exception, after which the replay goes on. `replay(load_cases(), pack) == []` is the release bar now, and the test that runs in CI. The demo's set counts any hand-over as right and lists a different reason without failing it; this set fails it, because each rule case names the topic that must catch it.

**What keeps the set honest.** `coverage_problems` says what stops the set from being the bar: fewer than 100 cases, an id used twice, fewer than ten cases for a hand-over topic, a drafted case that names no passage or one that is not in the pack, a hand-over case with no topic. A team that removes cases to make a failing run pass sees it there.

**What a replay cannot show.** The conversations are recorded, so the replay tests the code around the model that step 8.4's assistant runs: rules, checks and adapters. It does not run step 8.5's stream or step 8.6's budgets and deadline. It cannot show whether a new prompt or a new model writes worse drafts, or misses a complaint that the triage used to find. Measuring that needs real replies on the same messages, scored against these expected outcomes, which is the work of course 5 of the track, [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).

## Check questions

```question
id: polite-draft
prompt: A refund case never reaches a model. Why does its recorded conversation still have a polite, cited draft?
options:
  - Because every case needs the same fields
  - So that a change that lets the refund through is drafted, and the replay reports it, instead of failing quietly for want of a draft
  - Because the model is asked anyway
answer: So that a change that lets the refund through is drafted, and the replay reports it, instead of failing quietly for want of a draft
explanation: >-
  The set must fail when the code is wrong. A refund that slips past the rules meets a draft that every later check
  accepts, which is exactly the failure the set is there to catch.
```

```question
id: reason-matters
prompt: >-
  A medical case is handed over with the reason "hand-over rule: Legal threats". Why is that a miss?
options:
  - It is not; any hand-over is right
  - Because it is right by luck, as the medical rule did not catch it, and the next medical message may not mention anything legal
  - Because legal messages are not handed over
answer: Because it is right by luck, as the medical rule did not catch it, and the next medical message may not mention anything legal
explanation: >-
  Each rule case names the topic that must catch it. A pass for the wrong reason hides a gap in the rule.
```

```question
id: replay-limits
prompt: The team changes the prompt, and the replay still passes. What does that show?
options:
  - That the new prompt writes better drafts
  - That the code around the model still keeps every rule on these conversations; not how real models answer the new prompt
  - Nothing at all
answer: That the code around the model still keeps every rule on these conversations; not how real models answer the new prompt
explanation: >-
  Recorded replies do not change with the prompt. Scoring real replies against the same expected outcomes is what
  shows the prompt's effect.
```

```question
id: grow
prompt: In your own words, what happens to the set after a guest message is handled wrongly in production?
answer: >-
  The message, made anonymous or rewritten as an invented one, joins the set with its right outcome and a recorded
  conversation that shows the failure, so the replay fails until the code is fixed, and keeps it fixed.
explanation: >-
  The set grows with every incident. That is how the release bar keeps up with what guests really write.
```

## Hands-on

`main.py` holds the whole assistant of step 8.4, `Case`, `load_cases` and `conversation_desk`; `cases.jsonl` holds the set. Read `test_main.py` first, then write two functions:

- `replay(cases, pack, providers, assistant, desk_for)`: one line per miss, every case replayed on every provider;
- `coverage_problems(cases, pack)`: what keeps the set from being the release bar.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/86   # this step's folder: 86 is step 8.7
python main.py
```

It counts the cases by topic, checks the set's coverage and replays every case on both providers. Then remove `"money back"` from the refund terms in `HANDOVER`, run it again, and read the lines it prints.

## Recap and next

104 recorded conversations, each with its expected outcome and reason, replayed through step 8.4's assistant on both providers; a coverage check that keeps the set from shrinking; and a clear line between what a replay shows and what only real replies can. **Next:** step 8.8 hands the assistant over: a pre-flight check, the CI workflow that runs this set, and a handover note.
