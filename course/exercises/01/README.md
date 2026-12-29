# Start here: the goal, the terms and the path

## Concept

A call to a large hosted model takes five lines of Python, and it works in a demo. In production the same five lines meet replies they were not written for: words around the JSON you asked for, an answer cut off at the token limit, values that do not exist, a service that is overloaded, a reply that takes twenty seconds, and a bill that grows with every word. The code is also tied to one provider, and every test of it costs money and gives a different answer each time. This course teaches the code around the call, so that a customer's team can trust it.

**The goal.** By the end of this course, you call frontier models from Python the way production teams do: with the Anthropic and OpenAI SDKs, answers in a shape you can check, tools the model can ask your code to run, replies that stream to the screen, retries and timeouts that stay inside a deadline, token and cost limits on every call, and a switch of provider, or to a free local model, that changes configuration and not code. Every test runs offline on recorded replies, at no cost. The capstone puts it all into the guest message assistant for a synthetic hotel, the first version of [hotels portfolio project 1, icode-hotel-guest-assistant](https://github.com/IcodeNet/icode-hotel-guest-assistant). Why: a front desk answers the same messages by hand, and a careless model call leaks data, makes up facts or runs up a bill; at the end you can show model calls that are checked, bounded in time and cost, and tested offline.

**Who it is for.** You have finished [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), course 1 of the track, or you already work the way it teaches: a project made with uv, code checked by ruff and mypy, data validated with Pydantic, tests with fakes of other systems, timeouts and retries, and a small FastAPI service. This course uses all of it and links back to it rather than teaching it again. You need no API key, and no knowledge of how models work inside.

**How it runs.** Every example follows the Acme Riverside Hotel, part of acme-hotels, the invented hotel group of course 1. Every guest, booking and message is made up. `npm run setup` installs the Anthropic and OpenAI SDKs, Pydantic, pytest and the tools of course 1 into the course's own Python environment. In every test the model is played by **recorded replies**: real-shaped answers saved as JSON and replayed through a fake transport, so the tests run offline, give the same answer every time and cost nothing.

```text
Module 0   start here: the goal, the terms, and a call that breaks
Module 1   two SDKs, one request: the Messages API, the Responses API, recorded replies and conversation state
Module 2   answers in a shape you can check: a schema from Pydantic, with both SDKs, one repair, the hotel's rules
Module 3   tool use: the model asks, your code decides and runs, in a bounded loop
Module 4   streaming: a reply in pieces, to the screen and through a service
Module 5   failures: the SDKs' retries and timeouts, which errors to retry, pacing, a deadline, a fallback, a log line
Module 6   tokens and money: counting, a ledger, budgets, prompt caching and batches
Module 7   switching providers: an interface of our own, LiteLLM and Ollama
Module 8   capstone (advanced): the acme-hotels guest message assistant
```

Modules 0 to 8 are written. [The course plan](https://github.com/IcodeNet/icode-course-fde-models/blob/main/docs/course-plan.md) sets out every step. Each module starts with what the module before it leaves unsolved.

**New to Icode Workshop?** Watch how it works before you go on: the [short video](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-90s.mp4) (1 minute 24 seconds) or the [full tour](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-3min.mp4) (3 minutes 20 seconds). Both show how to read a lesson, run the tests, reset your code and compare it with the solution. They are filmed in another iCode course, so the lessons look different and the buttons are the same. The voice is AI-generated, and [captions](https://github.com/IcodeNet/Icode-workshop/tree/main/docs/video) are available.

## Theory

**The main terms.** These come up in every module.

| Term | What it means | At the Acme Riverside Hotel |
|---|---|---|
| Frontier model and provider | A frontier model is one of the largest, most capable models, run by a company (the provider) on its own computers. You reach it over HTTP with an API key, and pay for what you use | The hotel's assistant calls a Claude model through Anthropic, or a GPT model through OpenAI |
| SDK | A provider's own library for calling its API from Python: `anthropic` and `openai` in this course. It builds the request, checks the reply's shape and retries some failures for you | `client.messages.create(...)` sends one guest message to the model |
| Messages API and Responses API | The request shapes of the two providers. Anthropic's Messages API takes a system prompt, a list of messages and a token limit, and answers with content blocks and a `stop_reason`. OpenAI's Responses API takes instructions and input, and answers with a list of output items | The same guest message, sent through either one |
| Token | The unit a model reads and writes: a word or a piece of one. Providers charge per token, and `max_tokens` caps how many the reply may have | A reply capped at 60 tokens stops in the middle of a sentence |
| Structured output | Asking the API to keep the reply to a JSON schema, which a Pydantic class describes, and checking the result | The model's sorting of a message is always `{"intent": ..., "urgent": ...}` |
| Tool use | The model asks your code to run a named function, with arguments. Your code checks the request, runs the function or refuses, and sends the result back | The model asks for tonight's free rooms; the code looks them up |
| Streaming | The reply arrives in pieces as the model writes it, as server-sent events, instead of all at the end | A draft reply appears on the front desk's screen word by word |
| Retryable error | A failure that a later try may not have: a rate limit (HTTP status 429), an overloaded service (529) or a server error (500). A bad request (400) or a wrong key (401) fails the same way every time | An overloaded service at 9pm is tried again; a wrong key is not |
| Budget | A limit you set on tokens and money: per call, per guest and per day | No single reply may cost more than the hotel decides |
| Gateway and local model | A gateway, LiteLLM in this course, gives one interface to many providers. A local model runs on your own computer with Ollama: free, private and offline | The same assistant runs on Claude, on GPT, or on a free model on a laptop |
| Recorded reply | A real-shaped reply saved as JSON and replayed by a fake transport (`httpx2.MockTransport`), so a test needs no network, no key and no money | Step 0.2's five replies, one of them an overloaded service |

How they differ:

- Structured output controls **the shape of the answer**. Tool use lets the model **ask for something to be done**, and your code decides whether it is.
- The SDK's own retries happen **inside one call**, without telling you. Your retries are a decision **you make**, inside a deadline. Module 5 makes sure only one of them retries.
- `max_tokens` limits **one reply**. A budget limits **what you spend**, across calls.
- A recorded reply tests **your code**. A real model tests **the prompt and the model**, which is the work of [Prompt engineering with local models](https://github.com/IcodeNet/icode-course-prompt-engineering) and of [course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).

**Where this course fits.** It is course 2 of the **forward deployed AI engineer** track: engineers who build AI systems inside a customer's organisation and stay until the customer's team runs them. Course 1 builds the engineering under every AI system; this course puts the model into it.

| Course | What it adds | Status |
|---|---|---|
| 1. [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python) | Projects, checks, validation, tests, calls to other systems and a service | Written |
| **2. Calling frontier models in production (this course)** | Calling hosted models safely: shapes, tools, streams, failures, cost and a switch of provider | Written |
| 3. [MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents) | Giving agents safe access to a customer's systems | Written |
| 4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval) | Finding the right passage in a customer's own documents | Written |
| 5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals) | Measuring an AI system before release, and watching it after | Written |
| 6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data) | Moving and preparing a customer's data for AI | Modules 0 to 6 written; Modules 7 and 8 coming soon, [its plan](https://github.com/IcodeNet/icode-course-fde-data/blob/main/docs/course-plan.md) |
| 7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship) | Containers and deployment where the customer runs things | Written |
| 8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone) | A whole engagement, from first meeting to handover | Written |

This course does not teach how to write a prompt. If prompting is new to you, [Prompt engineering with local models](https://github.com/IcodeNet/icode-course-prompt-engineering) teaches it, on a free local model. After this course, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents on the same ideas: structured output, tools and streaming, through a framework.

**What it costs: nothing.** No step needs an API key. A step that *can* use one, for a learner who wants to see a paid model answer, is marked **paid-optional**: its lesson says what a call costs, its tests still run without a key, and it reads the key from the environment (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`), never from a file in the repository. Never commit a key; `.env` files are ignored by git here.

**Try a real model for free (optional).** [Ollama](https://ollama.com/download) is a free program that runs open models on your own computer. No test needs it. To try the lessons on a real model at no cost, install it, then run `npm run local-model` in the `course` folder: it checks that Ollama runs, starts it if it is installed and stopped, and downloads the course's model, llama3.2 (about 2 GB, once). If Ollama is missing, it prints how to install it, and installs nothing itself. Step 1.3 is the first to use it, to record a real reply for free.

**A step.** Each step is a folder with a lesson (this page), a starter (`problem/`, shown as **Starter**), tests and a reference solution (`solution/`, shown as **Solution**). You edit your own copy of the starter in **Your code**, and the tests run with **Run tests**. A starter fails with `Not implemented: <function>` until you write the function. The tests are the specification: read them before you write code. [Step 0.1 of course 1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/01/README.md) explains the workshop's buttons in full.

## Check questions

```question
id: shape-or-tool
prompt: The hotel wants the model to look up tonight's free rooms before it drafts a reply. Which feature lets it?
options:
  - Structured output, because it controls the reply's shape
  - Tool use, because the model asks your code to run a function and your code decides
  - Streaming, because the reply arrives sooner
answer: Tool use, because the model asks your code to run a function and your code decides
explanation: >-
  Structured output only shapes the answer; it cannot fetch anything. With tool use the model asks for "free rooms
  tonight", your code checks the request and runs the look-up, and the result goes back to the model. Module 3 builds it.
```

```question
id: which-errors-retry
prompt: Which of these failures is worth trying again?
options:
  - 401, because the key may start working
  - 529, because the service is overloaded now and may not be in a moment
  - 400, because the model may read the request differently next time
answer: 529, because the service is overloaded now and may not be in a moment
explanation: >-
  An overloaded service (529), a rate limit (429) and a server error (500) can pass. A wrong key (401) and a bad
  request (400) fail the same way every time, so trying again only wastes time. Module 5 sorts every error this way.
```

```question
id: limit-or-budget
prompt: max_tokens is 300 on every call. Does that keep the hotel's spending under control?
options:
  - Yes, because no reply can be longer than 300 tokens
  - No, because it caps one reply, not how many calls are made or what the input costs
answer: No, because it caps one reply, not how many calls are made or what the input costs
explanation: >-
  The input is charged too, and a loop of calls can make a thousand capped replies. A budget counts tokens and money
  across calls and stops, or switches to a cheaper model, at a limit the hotel chooses. Module 6 builds it.
```

```question
id: why-recorded
prompt: In your own words, why do this course's tests use recorded replies rather than a real model?
answer: >-
  A recorded reply gives the same answer every time, needs no network or key and costs nothing, so a test that fails
  points at our code. It can also play replies that are hard to get on demand, such as an overloaded service or a reply
  cut off at the token limit.
explanation: >-
  A real model tests the prompt and the model, and its answers change from run to run. Our code must handle the rare
  replies too, so the tests replay them on purpose. Module 1 records real replies
  for a learner who chooses to.
```

## Hands-on

Before the lessons, check that this computer has the SDKs at the versions the course is tested with, and see that no API key is needed. `main.py` holds `NEEDED`, the oldest version of each package the course supports, and `installed_versions()`, which asks Python which versions are installed. Write two functions, and read `test_main.py` first:

- `readiness(found)` compares each installed version with `NEEDED` and returns one line per problem, saying what to run. Read each version with `packaging.version.Version`, which compares release numbers as numbers and puts a pre-release such as `3.76.1rc1` before `3.76.1`. [Step 0.1 of course 1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/01/README.md) shows why versions compared as text go wrong.
- `key_report(env)` says, for `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`, whether each is set, and never shows its value. It covers only these two keys: the Anthropic SDK can also find a token or a saved profile, and the OpenAI SDK an admin key; step 1.3 covers those. A key is a password: it never goes into a log, an error message or a screenshot, not even its first few characters.

Press **Run tests**. Red at the start is normal. The last test, `test_this_computer_is_ready`, asks the real packages in the course's environment: if it still fails once the others pass, its message says what to fix.

**Then run it.** Leave the terminal that runs `npm start` open. Open a second one, go to the `course` folder in it, and run:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/01   # this step's folder: 01 is step 0.1
python main.py
```

On Windows, activate with `.venv\Scripts\activate`. With no keys set, it says that the course does not need them. `npm run doctor` checks the same packages from the workshop's side, and says whether Ollama is running.

## Recap and next

You know the goal of the course, its main terms and how they differ, where it sits on the forward deployed AI engineer track, that it costs nothing, and that your computer is ready. **Next:** step 0.2, a five-line call that sorts the hotel's guest messages, and the four replies that break it.
