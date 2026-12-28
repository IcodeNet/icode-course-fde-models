# Calling frontier models in production

A call to a large hosted model takes five lines of Python, and it works in a demo. In production those lines meet replies they were not written for: words around the JSON, an answer cut off at the token limit, values that do not exist, an overloaded service, a reply that takes twenty seconds, and a bill that grows with every word. This course teaches the code around the call, so that a customer's team can trust it.

**The goal:** call frontier models from Python the way production teams do, with the [Anthropic](https://github.com/anthropics/anthropic-sdk-python) and [OpenAI](https://github.com/openai/openai-python) SDKs: answers in a shape you can check, tools the model can ask your code to run, streamed replies, retries and timeouts inside a deadline, token and cost limits, and a switch of provider, through [LiteLLM](https://docs.litellm.ai/) or to a free local model with [Ollama](https://ollama.com/), that changes configuration and not code.

**What we build:** step by step, the guest message assistant of the Acme Riverside Hotel: it reads a guest's message, sorts it and drafts a reply for the front desk to check. It is the first version of [hotels portfolio project 1, icode-hotel-guest-assistant](https://github.com/IcodeNet/icode-hotel-guest-assistant).

**Why:** a front desk answers the same messages by hand at all hours, and a careless model call can leak guest data, make up facts or run up a bill. At the end you can show an employer or a customer model calls that are checked, kept inside a deadline and a budget, and tested offline.

**Who it is for:** people who have finished [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), course 1 of the track, or who already work the way it teaches (uv, ruff, mypy, Pydantic, tests with fakes, timeouts and retries, FastAPI). This course uses those conventions and links back to them rather than teaching them again.

**Free and offline.** There is no account, no API key and no charge. In every test the model is played by recorded replies, replayed through a fake transport, so the tests run offline, give the same answer every time and cost nothing; CI never calls a provider. Trying a real model is optional: free with Ollama on your own computer, or with your own Anthropic or OpenAI key in a step marked **paid-optional**, read from the environment and never committed. Every example follows the Acme Riverside Hotel, part of acme-hotels, an invented hotel group: every guest, booking and message is made up. `npm run setup` installs the packages the lessons use into the course's own Python environment, at the versions pinned in [`pyproject.toml`](pyproject.toml) and [`requirements.lock`](requirements.lock).

Every lesson connects a concept, the theory with links to official sources, check questions with explained answers, and a coding task with tests, in [Icode Workshop](https://github.com/IcodeNet/Icode-workshop), the course engine. The plan of the whole course is [`docs/course-plan.md`](docs/course-plan.md).

## The lessons

| # | Lesson | The idea | You build | Status |
|---|---|---|---|---|
| 0.1 | Start here | The goal, the main terms and the path, and why the course needs no key | A check that this computer has the SDKs, and a report on API keys that never shows a key | Written |
| 0.2 | One call to a model meets real replies | A call that trusts the reply breaks on words around the JSON, a cut-off reply, made-up values and an overloaded service, which the SDK has already tried three times | A triage of the hotel's guest messages that sends every unclear reply to a person, with a reason | Written |
| 0.3 | Recap | What Module 0 solved | | Written |
| 1.1 | The Messages API, piece by piece | Everything a request carries and every part of the reply, with all eight stop reasons; the least personal data the answer needs | A request with a first name and a room type, not the booking, and a typed `Reply` of our own from a `Message` | Written |
| 1.2 | The same request through the Responses API | The same request with OpenAI's names, `store` off for a one-off draft, and the traps of `output_text` | The same `Reply` from a `Response`, status first | Written |
| 1.3 | Recorded replies: record once, replay for ever | A real reply recorded once, free with Ollama or with your own key (**paid-optional**), with no key, id or guest data kept | A recorder that scrubs, a replayer that refuses unknown requests, and a report of every credential the SDKs could find | Written |
| 1.4 | Conversation state: who keeps the history | The whole history sent by us, or kept by the provider with `previous_response_id`; what each sends, costs and keeps | One conversation held both ways | Written |
| 1.5 | Recap | What Module 1 solved | | Written |
| 2.1 | A schema from a Pydantic class, with the Anthropic SDK | One class is both the schema the request sends and the check on the reply; what the SDK changes on the way | A `Triage` class with every field required and no extra fields, sent with `messages.parse` | Written |
| 2.2 | The same with the Responses API | The same class as a strict schema; why a default changes it; `output_parsed` after the status | The same triage with `responses.parse`, and a check that refuses a class a strict schema cannot keep | Written |
| 2.3 | When the shape still fails | Why a reply ended, read before its text: refusals, cut-off replies, `schema_enforcement_failed`, incomplete responses | One repair with the reason for a reply that broke the schema, a person for the rest, never a loop | Written |
| 2.4 | Rules the schema cannot hold | What no schema can say: a room the hotel has, a date that is not past | Pydantic validators with the hotel's facts passed in as the validation context | Written |
| 2.5 | Recap | What Module 2 solved | | Written |
| 3.1 | One tool, one round trip | The model asks for a tool; the code checks the name and the input, runs it, and sends the result with the same id | A breakfast-times tool with an input schema from Pydantic, one `tool_use` and one `tool_result` | Written |
| 3.2 | The same tool through the Responses API | `function_call` items whose arguments are a JSON string the model wrote | The same round trip, the arguments parsed and validated before the tool runs | Written |
| 3.3 | Tool input and tool results are untrusted | An allow-list, the guest's own bookings only, errors back to the model, and a booking note that tries to give orders | A booking tool that never raises, results marked as data, and a plain-code check on every draft | Written |
| 3.4 | A bounded loop | Caps on requests and tool calls, `tool_choice`, and changes that wait for a person | A loop that answers in limits and queues a change to a booking for a member of staff | Written |
| 3.5 | Recap | What Module 3 solved | | Written |
| 4.1 | Server-sent events from the Messages API | Text shown as it arrives; the stop reason, the tokens and a tool's input read at the end | A stream reader that puts each piece on the screen and judges the draft at `message_stop` | Written |
| 4.2 | Streaming events from the Responses API | OpenAI's four ways for a stream to end, and an error event the SDK does not raise | One stream type of our own, `Delta` pieces and one `End`, for both providers | Written |
| 4.3 | A stream through a FastAPI service | The async clients, server-sent events to the front desk's screen, and a screen that goes away | A relay that closes the model's stream at once when the screen disconnects | Written |
| 4.4 | A stream that breaks | A connection lost halfway: what the screen shows, and what is saved | A draft saved only when it is finished, with a notice on the screen otherwise | Written |
| 4.5 | Recap | What Module 4 solved | | Written |
| 5.1 | What the SDKs already do | Two retries, a ten-minute read timeout, and waits a reply asks for | A guest-facing copy of the client with `with_options`, and the wait a reply asks for | Written |
| 5.2 | Which errors to retry | Each status by name; only failures that could succeed unchanged | One layer of retries with tenacity, the SDK's off | Written |
| 5.3 | Pacing calls with the rate-limit headers | Requests and tokens left, and when they reset | A wait before a call that would meet a 429 | Written |
| 5.4 | One deadline for the whole answer | Timeouts per attempt add up; the guest feels the total | Each attempt limited in all to the time left, waits included | Written |
| 5.5 | A fallback model or provider | A second model only when it helps, chosen in settings | A fallback on an overload only, with an answer that says who wrote it | Written |
| 5.6 | One log line per model call | The facts a team needs, and none of the guest's words | One structlog line per call, retries and all | Written |
| 5.7 | Recap | What Module 5 solved | | Written |
| 6.1 | Counting tokens before you send | Each provider's own count, the model's window and the hotel's cap | A request counted, judged and refused before it is sent | Written |
| 6.2 | A cost ledger from `usage` | Fresh input, cache writes, cache reads and output, each priced once, from a price list kept as data | A ledger of every reply, with the request id, in exact money | Written |
| 6.3 | Budgets per call, per guest and per day | The tightest of three budgets, decided before the call | `max_tokens` from the money left: shorten, switch model, or refuse | Written |
| 6.4 | Prompt caching | The part every call shares, read from the cache | One cache marker on the hotel's pack, a steady prefix and one cache key | Written |
| 6.5 | Batches for work that can wait | Work nobody waits for, in one batch within a day | The overnight re-triage, polled with a limit and read back by custom id | Written |
| 6.6 | Recap | What Module 6 solved | | Written |
| 7.1 | An interface of our own | One `Protocol` in the hotel's words, an adapter per SDK, the provider chosen in settings | Two adapters that return only the hotel's types and raise only its own error | Written |
| 7.2 | Contract tests: every adapter passes the same tests | The interface's promises written once and checked for every adapter | A contract of ten rules, tested itself with adapters broken on purpose | Written |
| 7.3 | LiteLLM as an adapter | What a gateway adds, what it hides, and what it costs to depend on one | A LiteLLM adapter tested with `mock_response`, held to the contract, pinned with hashes | Written |
| 7.4 | A free local model with Ollama | A local model through the same interface, measured before it is trusted | An Ollama adapter that validates every reply, and a score against a hosted model on a recorded set | Written |
| 7.5 | Recap | What Module 7 solved | | Written |
| 8.1 | The brief and the contract | What the front desk asks for, and how anyone knows it is ready | A pack of passages with ids, a citation rule in code, and a release bar written as tests | Written |
| 8.2 | Hand-over rules in code, then triage | The model never decides that a message is safe to answer | Rules before any call and again on the draft, and a triage on both providers that can only add a hand-over | Written |
| 8.3 | Finding the answer with a tool | The pack out of the instructions; citations held to what the model read | A pack look-up tool in plain code, its result marked as data, citations checked against what it returned | Written |
| 8.4 | Guest text and tool results are data, not instructions | Instructions hidden in a message, a booking note or a passage | Every source marked as data, instructions found in code, the hand-over decision kept in code | Written |
| 8.5 | The draft streamed to the staff screen | A person approves, edits or rejects every draft; nothing is sent | Server-sent events, a draft offered only once it passes its checks, decisions logged without guest text | Written |
| 8.6 | Limits in one place | The deadline, the fallback and the budgets, together, on the async clients | One settings class, each call sized at its own model's price inside one deadline, a ledger from usage | Written |
| 8.7 | A regression set of recorded conversations | Step 8.4's assistant (rules, look-up and checks), on 104 messages, after every change | 104 recorded conversations replayed on both providers, ten or more for each hand-over topic | Written |
| 8.8 | Delivery and handover | The customer's team runs it after you | A pre-flight check, a CI workflow and a handover note the code keeps in step | Written |
| 8.9 | Recap | What Module 8 solved | | Written |

The # column is the step number that the workshop shows: the module, a dot, and the step's place in the module.

## Where this course fits

It is course 2 of the **forward deployed AI engineer** track. A forward deployed engineer works inside a customer's organisation: they find the problem, build a working AI system, take it into production and stay until the customer's team has adopted it.

1. [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python): the engineering under every AI system.
2. **This course:** calling hosted models safely. Its capstone builds the first version of the hotel guest message assistant, [icode-hotel-guest-assistant](https://github.com/IcodeNet/icode-hotel-guest-assistant), a project in iCode's hotels portfolio.
3. [MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents).
4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval).
5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).
6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data).
7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship).
8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone).

This course takes the prompt as given. [Prompt engineering with local models](https://github.com/IcodeNet/icode-course-prompt-engineering) teaches how to write it, and [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents on the same ideas later on the path.

## What you need

- **Python 3.12 or later**, from [python.org](https://www.python.org/downloads/).
- **Node.js 22.13 or later**, with npm. You write Python; Node.js runs Icode Workshop.
- **Git.**
- **Optional: [Ollama](https://ollama.com/download)**, to try a real model for free. `npm run local-model` checks it and prepares the course's model. No test needs it.

## Start

```sh
git clone https://github.com/IcodeNet/icode-course-fde-models.git
cd icode-course-fde-models/course
npm run help     # shows the set-up step by step; it only looks, so run it whenever you are unsure
npm run setup    # installs the course engine and a private Python environment in course/.venv
npm run doctor   # checks the engine, Node.js, Python, the packages, and whether Ollama runs (optional)
npm start        # opens the workshop at http://127.0.0.1:5173
```

Run every `npm` command in the `course` folder. `npm run setup` installs the exact package versions from `requirements.lock` into a virtual environment, a private folder of Python packages, so nothing is installed system-wide. It then checks that the installed versions are the ones the lock pins (`icode/lock_check.py`); pip checks a package's hash, its fingerprint in the lock, only when it downloads it, so to reinstall everything from the lock, delete `course/.venv` and run `npm run setup` again.

**Updating a checkout you set up before?** Run `npm run setup` again after you pull: Module 7 adds LiteLLM and the Ollama client, and `npm run doctor` reports them missing until setup has run. `requirements.lock` holds a hash for every file, but pip checks hashes only for what it installs: a package already in `course/.venv` is kept as it is. For a fresh check of every file, delete `course/.venv` and run `npm run setup`. And leave `LITELLM_LOCAL_MODEL_COST_MAP` unset, or set to `True`: the course sets it to `True` only when it is not set already, and a value of `False` in your environment would let LiteLLM fetch its price list from the internet when it is imported.

Pick a lesson, edit **Your code**, then choose **Run tests**. Your work is saved in `course/.workshop/`, which git ignores. **Reset your code to the starter** brings the starter back and keeps a backup.

Each lesson has commands to run yourself, in the step's own folder:

```sh
cd course
source .venv/bin/activate                          # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/02          # the step's folder: 02 for step 0.2
python main.py
```

The folder is the step's ID; [`docs/authoring.md`](docs/authoring.md#reserved-ids) lists every ID with its step number.

### Run it in the cloud (GitHub Codespaces)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/IcodeNet/icode-course-fde-models)

The dev container comes with Node.js 22, Python 3.12 and Git. When the codespace is created it runs `cd course && npm run setup`; each time a client attaches, the workshop starts and opens in a browser tab (port 5173). Keep the forwarded ports private, the default. A codespace runs under your own GitHub account and uses its monthly allowance ([how Codespaces use is measured](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)). Stop it when you take a break. Your progress in `course/.workshop/` lives in the codespace, not in git, so pushing does not save it, and deleting the codespace deletes your progress. Before you delete it, download that folder or copy the files you want to keep.

## Course commands

From `course/`:

| Command | What it does |
|---|---|
| `npm run help` | A set-up tutorial in the terminal: shows what is done, explains each step and gives the next command. It changes nothing |
| `npm run setup` | Installs the engine and the Python environment, with the Anthropic and OpenAI SDKs, httpx2, Pydantic, packaging, pytest, uv, ruff and mypy |
| `npm run doctor` | Checks the engine, Node.js, Python, the packages and the uv, ruff and mypy commands, and says whether Ollama runs |
| `npm run local-model` | Optional: checks Ollama, starts it, and downloads the course's free model, llama3.2. It installs no program itself |
| `npm start` | Starts the workshop |
| `npm run validate` | Checks the course structure and the check questions |
| `npm run typecheck` | mypy in strict mode on each solution's code, then `ruff check` and `ruff format --check` |
| `npm test` | Checks that every starter fails, every solution passes, and the learner journey works. Each step runs within its own time limit, the one a learner gets: 15 seconds, or the `testTimeoutSeconds` in its `lab.json` |
| `npm run test:tools` | Unit tests for the course's runner scripts, then the repository's own tests |
| `npm run test:browser` | The learner journey in the real workshop, in a headless browser (`npx playwright install chromium` once first) |
| `npm run certificate -- --name "Your name"` | Issues a certificate once every coding task passes |

The repository's own tests, in [`tests/`](tests/), check that the pins agree, that every step has the same tests and given files in its starter and solution, that no file holds anything that looks like a key, that the SDKs behave as the lessons say, and that each lesson's tests catch the bugs planted in copies of its solution.

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push and pull request: the link checker's unit tests and a JSON check of the manifests (`verify`), then set-up, the doctor, `typecheck`, the tooling and repository tests, `validate`, the engine acceptance and the browser acceptance (`course`). No step needs provider access, an API key or Ollama. Set-up and the browser install (`npx playwright install --with-deps chromium`) download packages, so they need the network; the tests after them do not. [`.github/workflows/links.yml`](.github/workflows/links.yml) checks external links in changed Markdown files on pull requests, and every link every night.

## Reporting a problem

In the workshop, the flag in each step header (**Report a problem with this step**) opens a new issue with the step and versions filled in. You can also open one from [Issues](https://github.com/IcodeNet/icode-course-fde-models/issues/new/choose). Never include keys, tokens or personal data.

## Licence

[MIT](LICENSE), copyright iCode.net Limited.
