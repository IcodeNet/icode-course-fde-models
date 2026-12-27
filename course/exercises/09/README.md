# Recap: what we learned

Module 0 sets the goal of the course and shows the problem it solves: a call to a model that works on the reply it was written for, and breaks on the replies a real model and a real service send. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 0.1 · Start here: the goal, the terms and the path

- **The problem.** A model call takes five lines, and the words for what goes around it (structured output, tool use, streaming, retryable errors, budgets, gateways) are easy to mix up. Tests that call a real model cost money and change from run to run.
- **Our approach.** One table of terms with an example of each, and how they differ: structured output shapes the answer, tool use lets the model ask for something to be done; the SDK's retries happen inside a call, ours are a decision; `max_tokens` limits one reply, a budget limits spending. A readiness check that reads versions with `packaging`, and a report on API keys that never shows a key.
- **In production?** Yes. Teams pin the SDK versions, because the SDKs change often and a major release can change what your code passes in: the current major releases of both are built on httpx2, so a fake made for httpx does not see their requests. Keys come from the environment or a secret store, are never logged, and are never needed by the test suite.

### 0.2 · One call to a model meets real replies

- **The problem.** The first script crashes on a reply with words around the JSON, on a reply cut off at the token limit and on an overloaded service, and accepts an intent and an urgency that do not exist. The SDK has already tried the overloaded call three times before the script sees the error.
- **Our approach.** Read `stop_reason` first; parse the text without repairing it; validate it strictly with Pydantic; turn the SDK's errors into a reason; send every unclear message to a person, and keep the guest's words out of the reason.
- **In production?** Yes, with two changes that later modules make: Module 2 asks the API for a schema, so the words and the made-up values become rare, and Module 5 decides who retries an overloaded call, how often, and within what deadline. The rule stays: never guess, never stop the batch, always say why.

## Check questions

```question
id: recap-two-checks
prompt: Module 2 asks the API to keep every reply to the Triage schema. Is the Pydantic check in read_reply still needed?
options:
  - No, because the API guarantees the schema
  - Yes, because a reply can still stop early, be refused, or come from a provider or model that does not keep to it
answer: Yes, because a reply can still stop early, be refused, or come from a provider or model that does not keep to it
explanation: >-
  Structured output makes a wrong shape rare, not impossible: a reply cut off at the token limit or refused is still
  possible, and Module 7 switches to providers and local models that keep to a schema in different ways. The reply is
  data from outside the program, so it is always validated.
```

```question
id: recap-retries-multiply
prompt: The SDK retries an overloaded call twice, and the hotel's code wraps every call in its own loop of three tries. How many requests can one guest message send?
options:
  - "3"
  - "6"
  - "9"
answer: "9"
explanation: >-
  Each of the code's three tries is one SDK call, and each SDK call can send three requests. Retries in two layers
  multiply. Module 5 keeps them in one layer, inside one deadline.
```

```question
id: recap-recorded
prompt: In your own words, what can a test with recorded replies prove, and what can it not?
answer: >-
  It proves that our code handles each recorded reply covered by the tests, including rare ones such as an overloaded
  service or a reply cut off at the limit, every time and at no cost. It cannot prove that a real model answers a given message well:
  that needs a real model and a measurement.
explanation: >-
  The two are different tests. Measuring how well a model and prompt answer is the work of the prompt engineering course
  and course 5, Eval gates and production monitoring; this course makes the code around the call correct.
```

## Further reading

- [Anthropic SDK for Python](https://github.com/anthropics/anthropic-sdk-python), its README and its migration guide to httpx2
- [httpx2](https://github.com/pydantic/httpx2), the HTTP library under both SDKs, with its `MockTransport`
- [packaging: version handling](https://packaging.pypa.io/en/stable/version.html), how `Version` orders releases and pre-releases
- [Pydantic: strict mode](https://pydantic.dev/docs/validation/latest/concepts/strict_mode/), why `"yes"` is not read as `True`
- [Prompt engineering with local models](https://github.com/IcodeNet/icode-course-prompt-engineering) and [course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals), where answers are measured

**Next:** Module 1 makes the same request with both SDKs, the Messages API and the Responses API, and records real replies for the tests.
