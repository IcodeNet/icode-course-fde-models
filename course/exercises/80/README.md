# The brief and the contract

## Concept

Modules 1 to 7 each solve one part of calling a model: the request, the shape of the reply, tools, streaming, failures, cost and the provider. None of them says what the hotel actually needs from the assistant, or how anyone would know that it is ready. Module 8 builds the Acme Riverside Hotel's guest message assistant, the first version of **Hotels 1, the guest message assistant**, from iCode's hotels portfolio. It starts where a forward deployed engineer starts with a customer: the brief, the facts the assistant may use, and the bar it must clear before release, written as tests before any model is called.

## Theory

**The brief.** `BRIEF` is the front desk's request in its own words. The assistant drafts and a member of staff approves, edits or rejects: nothing is ever sent by the assistant. It answers from the hotel's information pack only, and cites each passage it uses. A question the pack cannot answer goes to a person. So does a message about payments, refunds, a complaint, safety, a medical need or a legal threat, and a question about the hours, prices or tickets of a place outside the hotel. These are the rules of the [Hotels 1 demo](https://github.com/IcodeNet/icode-hotel-guest-assistant), kept for the Acme Riverside Hotel (its `README.md` and `hotel_assistant/rules.py`).

**The information pack, as passages with ids.** `pack.md` holds the hotel's facts, one **passage** per topic. Each passage starts with `## ID | Title`, and its id is capital letters, a hyphen and two digits, such as `PARKING-01`, as in the demo's pack. `load_pack` (given) reads the file into a dictionary of `Passage`s by id. It stops at an id of the wrong form, an id used twice or a passage with no text, so a broken pack stops the service at start-up instead of turning into drafts that cite nothing. The pack is invented, and holds facts about the hotel only.

**A citation is checkable; a claim is not.** A draft cites a passage by its id in square brackets: `[PARKING-01]`. The brackets make a citation something code can find (`CITATION`), and the id makes it something code can check: it is in the pack, or it is not. Code cannot tell whether a sentence is true. It can tell whether the draft points at a passage that exists, and a member of staff can then read that passage beside the draft. So the rule for one draft, `accept_draft`, is plain code, as the hand-over rules are in step 8.2:

- a draft that cites no passage goes to a person, because nothing in it can be checked;
- a draft that cites a passage that is not in the pack goes to a person, because the model made the passage up;
- any other draft goes to the staff screen, with its citations.

**What the citation check catches, and what it cannot.** A model asked something the pack does not hold either says it does not know or makes something up. A made-up answer often cites nothing, or cites a passage that does not exist, and `accept_draft` hands such a draft over. In `recorded_drafts.json` (invented, written by hand), the model invents a `PETS-01` passage for a question about dogs, and cites nothing for a gym that the hotel does not have: both go to a person. But `accept_draft` checks only that each cited id is in the pack, not that the passage says what the draft claims. "Dogs are welcome [POOL-01]." cites a passage that exists, so it is drafted, though the pool passage says nothing about dogs. An existing citation does not prove that the passage supports the claim. That is why a member of staff reads every draft beside the passages it cites, and approves, edits or rejects it before anything is sent.

**The release bar, written as tests.** `RELEASE_BAR` lists invented guest messages, each with the outcome it must have: a draft that cites at least the passages named, or a person. `release_failures(answer, cases)` runs an assistant over every case and returns one line for each case it gets wrong. An error from the assistant is one more failure, and the check goes on, as step 7.2's contract does. The test that matters most is the one that stays: `release_failures(recorded_assistant(pack), RELEASE_BAR) == []`. Steps 8.2 to 8.6 each add more of the assistant (hand-over rules, a look-up tool, checks on untrusted text, a staff screen and limits), each tested on the messages its own step needs, and step 8.7 replaces this bar with a regression set of 104 recorded conversations, replayed through step 8.4's assistant.

**What the bar cannot show.** The drafts here are invented, so the bar tests the code's rules, not a model's answers. Whether a real model's drafts are good enough is measured on real replies, which course 5, [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals), turns into gates.

## Check questions

```question
id: why-cite
prompt: Why does every draft have to cite a passage of the pack?
options:
  - Because citations make a reply look more professional
  - Because code can check that a cited passage exists, and a member of staff can read it beside the draft; a claim with no citation cannot be checked at all
  - Because the model writes better with citations
answer: Because code can check that a cited passage exists, and a member of staff can read it beside the draft; a claim with no citation cannot be checked at all
explanation: >-
  Code cannot judge whether a sentence is true, but it can judge whether the draft points at a real passage. That
  turns "answer from the pack" into a rule a test can hold.
```

```question
id: invented-passage
prompt: A draft says "Dogs are welcome [PETS-01]", and the pack has no PETS-01. What happens to it?
options:
  - It goes to the staff screen, because it has a citation
  - It goes to a person, because it cites a passage that is not in the pack
  - The citation is removed and the draft is sent
answer: It goes to a person, because it cites a passage that is not in the pack
explanation: >-
  A citation to a passage that does not exist is the model making something up with the look of a source.
  accept_draft checks every id against the pack.
```

```question
id: out-of-pack
prompt: A guest asks whether they can bring their dog. The pack says nothing about pets, and the draft says "Dogs are welcome [POOL-01]." What does accept_draft do with it?
options:
  - It hands the draft to a person, because the pool passage says nothing about dogs
  - It sends the draft to the staff screen, because POOL-01 is in the pack and accept_draft checks only that a cited passage exists
  - It removes the citation and sends the draft to the guest
answer: It sends the draft to the staff screen, because POOL-01 is in the pack and accept_draft checks only that a cited passage exists
explanation: >-
  The citation check catches a draft that cites nothing or cites a passage that is not in the pack. It cannot tell
  whether a real passage supports the claim, so an existing citation proves nothing about the words beside it. That
  is why a member of staff reads every draft beside its passages before approving it. Step 8.2 adds rules in code
  that hand some questions to a person before any call, such as one about a place outside the hotel.
```

```question
id: bar-first
prompt: In your own words, why is the release bar written before any model is called?
answer: >-
  Because it states what "ready" means in terms the customer agreed to, so every later change, a new prompt, a new
  model or a new provider, is checked against the same cases instead of against someone's impression of a demo.
explanation: >-
  The bar is the contract between the team and the front desk. Writing it first keeps the rules from bending to fit
  whatever the first model happens to do.
```

## Hands-on

`main.py` holds the brief, `load_pack`, `Passage`, `Drafted`, `HandedOver`, `Case`, the release bar and `recorded_assistant`. Read `test_main.py` first, then write three functions:

- `cited(text)`: every passage id in square brackets, in the order first cited, each once;
- `accept_draft(text, pack)`: the rule for one draft;
- `release_failures(answer, cases)`: one line for each case the assistant gets wrong, and every case checked.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/80   # this step's folder: 80 is step 8.1
python main.py
```

It prints the brief, the outcome of each message of the release bar, and whether the recorded assistant passes it.

## Recap and next

A brief in the front desk's words, a pack of passages with ids, a citation rule in plain code, and a release bar that every later step must still pass. **Next:** step 8.2 puts the hand-over rules in code in front of the model, and the triage of Modules 2 and 7 behind them.
