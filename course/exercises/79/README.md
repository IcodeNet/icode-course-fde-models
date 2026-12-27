# Recap: what we learned

Module 7 makes the provider a setting: one interface in the hotel's own words, an adapter for each SDK, a contract that every adapter must keep, LiteLLM as one more adapter, and a free local model with Ollama, measured before it is trusted. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 7.1 · An interface of our own

- **The problem.** The hotel's own code had to know which SDK it called, its types and its errors.
- **Our approach.** A `Protocol` for sorting, drafting and streaming; an adapter per provider that returns only the hotel's types and raises only `DeskError`, with a kind that says what helps; the provider chosen in settings.
- **In production?** Yes. Teams keep the interface small, and the provider's own features inside its adapter.

### 7.2 · Contract tests: every adapter passes the same tests

- **The problem.** Each adapter's own tests check what its author thought of; two adapters can drift apart.
- **Our approach.** The interface's promises written once as rules, played in the same scenarios for every adapter, and the contract tested itself with adapters broken on purpose.
- **In production?** Yes, run in CI for every adapter, with a known gap stated in a test rather than hidden.

### 7.3 · LiteLLM as an adapter

- **The problem.** Each new provider means a new hand-written adapter.
- **Our approach.** LiteLLM behind the same interface: the provider always in front of the model's name, its OpenAI-shaped replies and errors turned into the hotel's own, tested with `mock_response`, and pinned exactly, with a hash for every file.
- **In production?** Often, for many providers; with its upgrades reviewed, because it sees every key, and a check that what its translation drops is not needed.

### 7.4 · A free local model with Ollama

- **The problem.** Every call so far goes to a paid, hosted provider, and a small local model's mistakes are unknown.
- **Our approach.** An Ollama adapter that asks for the schema and still validates the reply; the contract kept but for the refusal a local model cannot signal; `score` on a recorded set, local against hosted.
- **In production?** Yes, for work where cost or data location matters most, such as the overnight re-triage, after a measurement on real replies.

**In the capstone.** [Module 8](https://github.com/IcodeNet/icode-course-fde-models/blob/main/docs/course-plan.md#module-8--capstone-advanced-the-acme-hotels-guest-message-assistant), whose first steps are written and whose other steps are coming soon, builds the Acme Riverside Hotel's guest message assistant, the first version of [Hotels 1](https://github.com/IcodeNet/icode-hotel-guest-assistant), the guest message assistant of iCode's hotels portfolio, on this interface: it is to run on Anthropic, OpenAI or a free local model by a setting, with every adapter it ships held to this contract; its step 8.2, hand-over rules in code, then triage, runs Module 2's triage on both providers through this interface. The portfolio repository that iCode plans to build from the capstone keeps the same seam, so a customer's own provider would be one more adapter.

## Check questions

```question
id: recap-seam
prompt: Where does the knowledge of which provider is in use live, after Module 7?
options:
  - In every function that calls a model
  - In the settings and the adapters only
  - In the Triage class
answer: In the settings and the adapters only
explanation: >-
  The rest of the code is handed a DeskModel and catches DeskError. A provider's types never pass the adapter.
```

```question
id: recap-contract
prompt: In your own words, why is the contract tested with adapters that are broken on purpose?
answer: >-
  Because a check that never fails proves nothing. Each broken adapter makes one known mistake, such as letting an
  SDK error through, and the contract must report it under the right rule; only then do the real adapters' passes
  mean something.
explanation: >-
  The same idea as the planted bugs in this course's own repository: the tests are tested.
```

```question
id: recap-gateway
prompt: What does LiteLLM change about the errors the hotel sees?
options:
  - Nothing, they are each provider's own
  - Those a call raises arrive as kinds of the OpenAI SDK's errors, whatever the provider, until the adapter turns them into DeskError
  - They are all swallowed
answer: Those a call raises arrive as kinds of the OpenAI SDK's errors, whatever the provider, until the adapter turns them into DeskError
explanation: >-
  A gateway translates. The adapter's mapping keeps the hotel's code free of that translation as well.
```

```question
id: recap-local
prompt: Why is the local model measured on a recorded set before it is used?
options:
  - Because Ollama requires it
  - Because a small model makes more mistakes, and a number on the same messages, not a guess, decides where it is good enough
  - Because local models are always worse
answer: Because a small model makes more mistakes, and a number on the same messages, not a guess, decides where it is good enough
explanation: >-
  The step's set is invented and shows the method; a real decision needs real replies on many more messages.
```

## Further reading

- [PEP 544](https://peps.python.org/pep-0544/): protocols and structural typing in Python.
- [LiteLLM's documentation](https://docs.litellm.ai/) and its security reports for [March](https://docs.litellm.ai/blog/security-update-march-2026) and [October 2026](https://docs.litellm.ai/blog/security-incident-oct-21-2026).
- [Ollama](https://ollama.com/download), and step 1.3 of this course, which points both SDKs at Ollama's compatible endpoints to record replies for free.
