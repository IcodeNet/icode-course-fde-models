# Hand-over rules in code, then triage

## Concept

Step 8.1's release bar sends to a person every draft that cites nothing or cites a passage that does not exist. It does nothing about a message that should never get a draft at all: a refund, a complaint, a medical need. A polite, well-cited reply to a guest who has just asked for their money back is still the wrong answer, because a person has to decide it. This step puts the brief's hand-over rules in front of the model, in plain code, and then the model's triage of Modules 2 and 7 behind them, on both providers.

## Theory

**The model never decides that a message is safe to answer.** `HANDOVER` holds a list of words and phrases for each sensitive topic: payments, refunds, safety, complaints, medical needs and legal threats. They are all the English terms of the [Hotels 1 demo's rules](https://github.com/IcodeNet/icode-hotel-guest-assistant/blob/main/hotel_assistant/rules.py), with the same meaning for each. A term is a whole word or phrase, or a stem ending in `*`, such as `refund*`, that matches any word starting with it. `compile_term` (given) turns each into a pattern with word boundaries (`\b`), so `ill`, a medical term, does not match inside "still". `normalise` (given) lowers the case and removes accents first, so "REFUND" is a refund too. Smoke counts as a hazard only in context, as in the demo: "There is smoke in the corridor" and "The room is smoky" go to a person, and "Can I smoke on my balcony?" does not. You write `rule_matches(text)`: every topic the text falls into, once each, with the words that matched.

**Cautious on purpose.** "Can I charge my phone?" matches `charge` and goes to a person. The demo accepts that trade, and so does this course: a false alarm costs a member of staff a minute, and a missed one can cost a guest their safety or the hotel a dispute. Plain code can be read, tested and changed by the hotel's own team, word by word; a model's judgement cannot.

**Places outside the hotel.** The pack holds facts about the hotel only. The opening hours, prices, timetables and tickets of places outside it change, so `asks_outside` (given) hands over a message that asks for one of those details (`LIVE_DETAILS`, the demo's list, with `times` and `last boat` among them) and names nothing of the hotel's (`HOTEL_WORDS`). The demo hands such a message over when the passage closest to it is about the island; this rule needs no list of real places: "What time does the town museum open?" and "What are the bus times?" go to a person, and "What time does the pool open?" does not.

**The order, in `answer`.** You write it:

1. the rules on the guest's message, before any call: a match goes to a person, and no model sees the message;
2. `asks_outside`, also before any call;
3. the model's triage (step 2.1's `Triage`, through step 7.1's `DeskModel`): a `complaint` goes to a person. The model can **add** a hand-over that the rules missed, such as "The staff at the desk were short with me", which holds none of the listed words. It can never **remove** one, because the rules have already run: a refund that the model labels `other` is still a refund;
4. the draft, judged by step 8.1's `accept_draft`: a draft that cites nothing, or cites a passage that is not in the pack, goes to a person;
5. the rules again, on the draft's text. A guest who writes "The room next door kept us awake all night" uses none of the words, the model calls it `other`, and its draft says "I am so sorry about the noise" and cites a passage. The second check finds `noise` and hands the message over.

Steps 4 and 5 run in the demo's order: the citations first, then the rules on the draft. Either order hands over the same drafts; the reason a person sees differs only for a draft that fails both checks.

A `DeskError` from either call, the triage or the draft, of any kind, goes to a person, with the kind in the reason: the assistant never stops on one message, as step 7.2's contract never stops on one rule. So the `try` holds both calls: a triage that works followed by a draft call that finds the service overloaded is still a hand-over, not a crash.

**Both providers, one interface.** `recorded_desk(provider, scenario)` builds step 7.1's `AnthropicDesk` or `OpenAIDesk` on invented recorded replies, a triage and then a draft. `answer` takes a `DeskModel` and never asks which provider it has, so every test of `answer` runs on both. The model sees the whole pack in its instructions here (`SYSTEM`); a later step of this module gives it a look-up tool instead.

**What the tests count.** Each recorded desk records the requests it received. A refund or a question about the town museum must leave that list empty: "before any call" is checked, not assumed. A complaint the triage finds must leave exactly one request, the triage, so no draft is ever asked for. A draft call that fails leaves two, and a person still answers. So does a draft that cites nothing, or cites a passage the model made up: `answer` must judge it with `accept_draft`. A draft that cites a made-up passage and also names a payment is handed over for its citation, because the citations are checked first.

## Check questions

```question
id: rules-first
prompt: A guest writes "I would like my money back for the second night." The model would label it "other" and draft a polite reply. What does the assistant do?
options:
  - Sends the polite draft to the staff screen, because the model said "other"
  - Hands it to a person before any call, because the refund rule matches "money back"
  - Asks the model whether it is a refund
answer: Hands it to a person before any call, because the refund rule matches "money back"
explanation: >-
  The rules run first, in plain code. The model's triage can add a hand-over, never remove one, and here it is
  never even asked.
```

```question
id: rules-again
prompt: Why do the rules run again on the draft?
options:
  - In case the guest edits the draft
  - Because a message can hold none of the words while the draft names the topic, as "kept us awake all night" and a draft about the noise
  - Because the first check is slow
answer: Because a message can hold none of the words while the draft names the topic, as "kept us awake all night" and a draft about the noise
explanation: >-
  The draft is a second chance to spot a sensitive message. It costs nothing to check, and it catches what the
  guest's wording hid.
```

```question
id: add-not-remove
prompt: In your own words, what does "the triage can add a hand-over but never remove one" mean for the code's order?
answer: >-
  The rules run before the triage and their decision is final, so nothing the model says can turn a matched message
  back into a draft. The triage runs only on messages the rules let through, and a complaint it finds is one more
  reason to hand over.
explanation: >-
  Plain code decides what must go to a person; the model can only make the assistant more careful.
```

```question
id: false-alarm
prompt: The message "Can I charge my phone in the room?" goes to a person. Is that a bug?
options:
  - Yes, the word list must be fixed at once
  - No, it is the cautious trade the rules make on purpose; a team may refine a term, with a test for both messages
  - No, because phones are a payment topic
answer: No, it is the cautious trade the rules make on purpose; a team may refine a term, with a test for both messages
explanation: >-
  A false alarm costs a minute of a person's time; a missed payment question can cost a dispute. A change to a term
  comes with tests for the message it should catch and the one it should let through.
```

## Hands-on

`main.py` holds step 7.1's interface and adapters, step 8.1's pack and citation rule, the hand-over terms, `normalise`, `compile_term`, `asks_outside` and the recorded desks. Read `test_main.py` first, then write two functions:

- `rule_matches(text)`: every topic the normalised text falls into, once each, in `HANDOVER`'s order;
- `answer(text, desk, pack)`: the five steps above, in that order.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/81   # this step's folder: 81 is step 8.2
python main.py
```

It answers each recorded scenario on both providers, with the number of calls each one made, and a question about a place outside the hotel, with none.

## Recap and next

Hand-over rules in plain code, run before any call and again on the draft; the model's triage behind them, able to add a hand-over and never to remove one; the same answer on both providers through one interface. **Next:** the recap goes back over the module so far. A later step of this module replaces the pack in the instructions with a look-up tool, and checks every citation against the passages the tool returned.
