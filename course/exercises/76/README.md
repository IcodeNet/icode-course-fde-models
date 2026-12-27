# A free local model with Ollama

## Concept

Steps 7.1 to 7.3 put the hotel's code behind one interface, with three adapters and one contract. Every one of them still calls a paid, hosted provider. [Ollama](https://ollama.com/download) runs a model on the hotel's own computer: no key, no bill per token, and no guest message leaving the building. Step 1.3 already points both SDKs at Ollama's compatible endpoints to record replies for free. This step does the other half: an adapter on the Ollama Python client, held to the same contract, and a measurement of what a small local model does worse than a hosted one, on the step's recorded set.

## Theory

**The Ollama client.** `ollama.Client(host=...)` talks to Ollama's own API (`/api/chat` here), and is built on httpx, the classic one, not httpx2: so its tests use `httpx.MockTransport`, and `recorded_ollama` plays the replies. The client reads `OLLAMA_HOST` and `OLLAMA_API_KEY` from the environment when it is not given a host and a key (`ollama/_client.py`, ollama 0.6.5); `OllamaDesk` is always handed a client with its host passed in, as every client in this course is built with its settings in code. `chat` takes a `format`, which can be a JSON schema: `OllamaDesk.triage` sends `Triage.model_json_schema()`, so the model is asked for the hotel's shape.

**Asked is not kept.** Asking for a schema is a request, not a promise, and this course trusts no reply's shape without checking it (steps 2.3 and 2.4). So the reply's text goes through `Triage.model_validate_json`, and a reply that does not fit becomes `DeskError("bad_reply", ...)`. That check goes after the `with ollama_errors(...)` block, not inside it: inside, the `ValidationError` it raises is caught by `ollama_errors`, which still gives `bad_reply` but with the detail "the reply is not in Ollama's shape", when the real cause is that the text is not a triage. A small model is the one most likely to need that check: in the recorded set below, two of its ten replies break the schema it was given.

**The contract, and the one promise it cannot keep.** `OllamaDesk` raises `DeskError` for every failure: Ollama out of reach is `unavailable`, whether the client reports it as the built-in `ConnectionError` (as ollama 0.6.5 does for a request that is not a stream) or as one of httpx's own errors (a stream that cannot connect, a timeout, a connection that breaks during a reply: all `httpx.TransportError`s); a reply that arrives but is not JSON makes the client raise `json.JSONDecodeError`, which is a `bad_reply`; a reply that is JSON of the wrong shape (a `content` that is a number, say) makes the client's own Pydantic models raise `pydantic.ValidationError`, also a `bad_reply`; `ollama.ResponseError` is judged by its status (step 5.2's rule), and a `done_reason` other than `stop` is a `bad_reply`. Step 7.2's contract then passes every rule but one: "a refusal is refused". A local model has no refusal signal of its own, so there is nothing for the adapter to turn into `refused`. The contract shows that gap instead of hiding it, and the test states it: a team that needs refusals handled on a local model adds its own check, such as step 3.3's plain-code check on every draft.

**Measured, not assumed.** `score(desk, cases)` triages every message of a set and counts the results that agree with a person's triage, the ones that differ, and the ones that failed. `compare` runs it for the local model and for a hosted one on the same ten messages in `recorded_set.json`. The replies there are **invented**, to show the kinds of mistake a small model makes (the wrong intent, an urgent message called routine, a field missing, `"yes"` for `true`), and the scores they give are not a measurement of any real model: local 6 agreed, 2 wrong, 2 failed; hosted 9 agreed and 1 wrong. To measure a real model, adapt step 1.3's recorder, which already points at Ollama: `npm run local-model` prepares `llama3.2`, free; loop over the ten cases of `recorded_set.json`; for each, send the case's text with Triage's schema as the `format`, as `OllamaDesk.triage` does, and save the scrubbed reply under a name of its own in `recorded.json`; then put those names in the cases' `local` fields and run `score` (or `compare`) on them. The hosted side is the same with step 1.3's paid-optional recording. Ten messages show the method; deciding between two models needs many more, which the capstone's regression set (step 8.7, coming soon) and [course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals) provide.

**When local is the right choice.** A local model costs no money per call and keeps data on the hotel's computer, at the price of the hotel's own hardware, a smaller model and more mistakes. With the interface of step 7.1, it is a setting: a team can send the overnight re-triage (step 6.5) to a local model and keep the guest-facing draft on a hosted one, and measure both.

## Check questions

```question
id: asked-not-kept
prompt: OllamaDesk.triage sends Triage's JSON schema as the format. Why does it still validate the reply?
options:
  - Because Ollama ignores the format
  - Because asking for a shape is not a promise that the reply keeps it, and a reply that does not fit must not reach the front desk as a triage
  - Because validation makes the reply faster
answer: Because asking for a shape is not a promise that the reply keeps it, and a reply that does not fit must not reach the front desk as a triage
explanation: >-
  The course checks every reply's shape, whoever wrote it. In the recorded set, two of the small model's ten replies
  break the schema it was sent.
```

```question
id: refusal-gap
prompt: Step 7.2's contract reports that OllamaDesk breaks "a refusal is refused". What does that mean?
options:
  - The adapter has a bug to fix
  - A local model gives no refusal signal, so there is nothing to map; a team that needs refusals handled adds its own check
  - Ollama refuses every request
answer: A local model gives no refusal signal, so there is nothing to map; a team that needs refusals handled adds its own check
explanation: >-
  A contract that reports a known gap is doing its job. The test states the gap, so it cannot grow unnoticed.
```

```question
id: invented-scores
prompt: The recorded set gives the local model 6 of 10 and the hosted model 9 of 10. What can a team conclude?
options:
  - The local model is worse by exactly three messages in ten
  - Nothing about real models; the replies are invented to show the method, and a decision needs real replies on many more messages
  - That hosted models are always better
answer: Nothing about real models; the replies are invented to show the method, and a decision needs real replies on many more messages
explanation: >-
  The scores show how score and compare work. Real numbers come from recording a real model's replies to a
  much larger set.
```

```question
id: ollama-not-running
prompt: Ollama is not running on the computer. What does OllamaDesk raise?
options:
  - ConnectionError
  - DeskError of the kind unavailable
  - Nothing; it waits for Ollama
answer: DeskError of the kind unavailable
explanation: >-
  The client raises the built-in ConnectionError, or an httpx error for a stream, and ollama_errors turns either
  into the hotel's own error, as every adapter must.
```

## Hands-on

`main.py` holds the interface and step 7.2's contract, the recorded Ollama client, `ollama_errors`, `check_done`, the `stream` method, `Case`, `Score`, the recorded set and `compare`. Read `test_main.py` first, then write three functions:

- `OllamaDesk.triage` and `OllamaDesk.draft`;
- `score(desk, cases)`, every case counted once.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/76   # this step's folder: 76 is step 7.4
python main.py
```

It sorts and drafts through the local adapter, runs step 7.2's contract against it, and compares the two scores on the recorded set.

## Recap and next

A local model through the same interface: its host passed in code, the schema asked for and then checked, its errors turned into the hotel's own, the contract kept but for the refusal it cannot signal, and a measurement on a recorded set instead of a guess. **Next:** the recap goes back over Module 7, and the capstone puts the interface, the limits and the contract into one service.
