# Contract tests: every adapter passes the same tests

## Concept

Step 7.1 gives the hotel one interface and two adapters, each with tests of its own. Those tests prove that each adapter does what its author thought of. They do not prove that the two behave the same: one adapter can call a 429 `unavailable` while the other calls it `rejected`, and the code above them, which was written against the interface, then works with one provider and breaks with the other. This step writes the interface's promises down once, as a **contract**, and runs the same contract against every adapter.

## Theory

**A contract is the interface's promises, written as checks.** `RULES` names ten promises, each played in one scenario: a triage comes back as the hotel's `Triage`; a draft is a `Draft` of plain text that says who wrote it; a stream yields plain strings; a busy service is `unavailable`; a wrong key is `rejected`; a refusal is `refused`; a cut-off reply, an empty one, or one that is not a triage, is a `bad_reply`; a stream that fails raises the hotel's error. `SCENARIOS` gives each provider's recording of each scenario, so every adapter meets the same situations through its own SDK.

**One suite, every adapter.** `contract_failures(make)` takes `make`, a function that builds an adapter played in a named scenario, and returns the rules that adapter breaks. The same call runs for Anthropic and for OpenAI, and steps 7.3 and 7.4 run it for LiteLLM and Ollama. This is what pytest's parametrisation does in many projects (one test, run once per adapter); here the contract is a function of its own, so the tests can check the contract itself as well as the adapters.

**The contract is tested too.** A contract that never fails proves nothing. So the tests hold a row of broken adapters, each a mistake an adapter could make: one that returns the SDK's message, one that lets an SDK error through, one that calls every failure `rejected`, one that accepts a cut-off reply, one whose stream stops quietly when it fails. Each must be reported under the rule it breaks. And `kept` must never raise: an adapter that raises something unexpected, or a factory that cannot even build the adapter, breaks the rule; it does not stop the check.

**Nothing but our error.** `raises_kind` is the heart of the error rules: a call keeps the promise only if it raises a `DeskError` of the right kind. A call that returns, or raises anything else, an SDK error included, breaks it. That is how the contract catches the most common adapter mistake: a provider error that escapes.

**Where the contract stops.** It checks behaviour that the recordings can show. It cannot show that a real model's answers are good, or that a provider's live API still sends what the recordings hold: a recorded reply tests the code, and a real model tests the prompt and the model (step 0.1). [Course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals), measures the answers.

## Check questions

```question
id: why-contract
prompt: Each adapter already has tests of its own. What does the contract add?
options:
  - Nothing, because the adapters' own tests are enough
  - The same promises checked for every adapter, so they cannot drift apart
  - Faster tests
answer: The same promises checked for every adapter, so they cannot drift apart
explanation: >-
  Tests written per adapter check what each author thought of. Code above the interface relies on all adapters
  behaving alike, which only a shared suite can show.
```

```question
id: escaping-error
prompt: An adapter lets openai.RateLimitError through instead of raising DeskError. Which rule reports it?
options:
  - None, because the call did fail
  - "a busy service is unavailable"
  - "draft returns a Draft of plain text"
answer: "a busy service is unavailable"
explanation: >-
  raises_kind wants a DeskError of the kind unavailable and nothing else. An SDK error leaving the adapter breaks the
  promise, even though the call failed as it should.
```

```question
id: test-the-contract
prompt: Why do the tests include adapters that are broken on purpose?
options:
  - To slow the suite down
  - To show that each rule really catches the mistake it is about; a contract that never fails proves nothing
  - Because the real adapters are broken
answer: To show that each rule really catches the mistake it is about; a contract that never fails proves nothing
explanation: >-
  Like the planted bugs in this course's own repository, a broken adapter is a test of the tests.
```

```question
id: kept-never-raises
prompt: An adapter raises RuntimeError from every method. What does contract_failures return?
options:
  - It raises RuntimeError
  - Every rule's name
  - An empty list
answer: Every rule's name
explanation: >-
  An unexpected exception breaks the rule it happened in. The check reports all of them instead of stopping at the
  first.
```

## Hands-on

`main.py` holds step 7.1's interface and both adapters, the recorded clients, `SCENARIOS`, `RULES` and the two scenario builders. Read `test_main.py` first, then write three functions:

- `raises_kind(call, kind)`, our error of that kind and nothing else;
- `kept(rule, make)`, one rule played on a fresh adapter, never raising;
- `contract_failures(make)`, every rule an adapter breaks.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/72   # this step's folder: 72 is step 7.2
python main.py
```

It runs the contract against both adapters and says which rules each breaks.

## Recap and next

The interface's promises written once as rules, played in the same scenarios for every adapter, and tested themselves with adapters broken on purpose. **Next:** step 7.3 adds LiteLLM as an adapter, and runs the same contract against it.
