# LiteLLM as an adapter

## Concept

Steps 7.1 and 7.2 give the hotel its own interface, two adapters and a contract that holds them to the same promises. Each new provider still means writing a new adapter by hand. A **gateway** library does that work once for many providers: [LiteLLM](https://docs.litellm.ai/) calls more than a hundred of them through one function, in the shape of OpenAI's Chat Completions. This step puts LiteLLM behind the hotel's interface as one more adapter, holds it to step 7.2's contract, and looks hard at what a gateway adds, what it hides and what it costs to depend on one.

## Theory

**One function, a prefix for the provider.** `litellm.completion(model="anthropic/claude-haiku-5-5", messages=[...])` calls Anthropic; `"ollama/llama3.2"` calls a local Ollama. The part before the slash is the provider. LiteLLM can guess the provider of a model it knows by name, but not of one it does not: `model="llama3.2"` with no prefix raises `BadRequestError` "LLM Provider NOT provided" (shown in the tests). So `model_id` always puts the prefix in front, from the settings, and never relies on the guess. LiteLLM also has `litellm.responses`, in the shape of OpenAI's Responses API; this adapter uses `completion`, the shape LiteLLM gives every provider.

**Tested without a call.** Every call here passes `mock_response`: LiteLLM then builds the reply itself, "for testing or debugging purposes", and sends nothing (`litellm/main.py`'s `mock_completion`, in litellm 1.113.7). A text becomes the reply's content; a whole reply, as a dict, sets its `finish_reason`; an error passed in, or a name such as `"litellm.RateLimitError"`, is raised; `"Exception: mock_streaming_error"` breaks a stream halfway. That is how `SCENARIOS` plays step 7.2's ten scenarios, and how the adapter passes the same contract as the other two.

**What a gateway hides.** Every reply comes back in one shape, whatever the provider: `choices[0].message.content` and a `finish_reason` of `stop`, `length` or `content_filter`. Anthropic's `stop_reason`, OpenAI's `status`, their usage fields and their error bodies are translated on the way. The errors are translated too: the errors a call raises are kinds of the OpenAI SDK's (`litellm.ServiceUnavailableError` is an `openai.APIStatusError`, checked in `tests/test_sdks.py`), so an Anthropic overload arrives looking like an OpenAI error. Not all of them carry a status: LiteLLM's catch-all `APIError` and its reply validation errors are `openai.APIError`s only, which `litellm_errors` judges by their `status_code` if they have one and calls `unavailable` if not. And a few of LiteLLM's exceptions, such as `BudgetExceededError`, `GuardrailRaisedException` and `ModelNotMappedError`, are plain Python exceptions, from features this adapter does not use. That is why `litellm_errors` maps LiteLLM's errors to `DeskError` itself: a caller that caught `openai.APIStatusError` would be catching a provider it may not be using. What the translation drops, such as a provider's own request id or a field LiteLLM does not carry, is gone for the log line of step 5.6; a team checks what it needs is still there before it chooses a gateway.

**What it costs to depend on one.** LiteLLM is large: its wheel alone is over 50 MB, and it brings boto3, tokenizers, huggingface-hub and aiohttp, among others. It also fetches a price list from the internet when it is imported, on a background thread, unless `LITELLM_LOCAL_MODEL_COST_MAP` is `True` (its own `get_model_cost_map.py`); `main.py` and the tests set that before the import, so the tests stay offline. They set it only when it is not set already, so leave it unset, or `True`, in your environment: `False` would let the import fetch from the internet. And it has been a target: malicious releases of it (a supply-chain compromise) were published on PyPI twice in 2026, built to steal credentials from the computers that installed them. In March, versions 1.82.7 and 1.82.8 were live on PyPI for about 40 minutes on 24 March before PyPI quarantined them ([LiteLLM's post](https://docs.litellm.ai/blog/security-update-march-2026); the advisories [PYSEC-2026-2](https://osv.dev/vulnerability/PYSEC-2026-2) and [GHSA-5mg7-485q-xm76](https://osv.dev/vulnerability/GHSA-5mg7-485q-xm76) list exactly those two). In October, version 1.107.0 was pushed to PyPI and Docker on 21 October, and LiteLLM's incident report says it was the only compromised release ([LiteLLM's incident post](https://docs.litellm.ai/blog/security-incident-oct-21-2026) and [its root cause](https://docs.litellm.ai/blog/security-incident-oct-21-2026-attack-chain)). The release pinned here, 1.113.7, is outside the three compromised versions: no advisory of a malicious release found as of 27 December 2026 lists it. That is a check against the versions named so far, not proof that 1.113.7 is clean, so a team keeps watching [OSV](https://osv.dev/) for the packages it depends on. Separately, in December 2026, flaws in LiteLLM's **proxy server** were disclosed, among them one rated critical (CVSS 9.9) published on 18 December as "Patched (Upgrade Available)", and OSV's [PYSEC-2026-2597](https://osv.dev/vulnerability/PYSEC-2026-2597). Their affected ranges were not checked for this course; the web address of [one write-up](https://www.beri.net/article/litellm-december-2026-advisories-ghsa-6g5v-any-virtual-key-provider-key-theft-no-cve-upgrade-1-114-1-1-113-7-1-112-9-1-108-33-log-check-key-rotation-checklist) lists 1.113.7 among the releases to upgrade to (found by a web search on 27 December 2026; its text was not read), which is not confirmed either. This course uses LiteLLM's Python SDK, `litellm.completion`, and never runs the proxy server, but a team that does checks those advisories first. So this course pins it exactly (`litellm==1.113.7`, released on 18 December 2026, after both incidents), and `requirements.lock` holds a hash for every file of every package: `npm run setup` installs only from the lock, and pip refuses a file whose hash differs from the one recorded (it checks what it installs; a package already in `course/.venv` is kept as it is). A team that adds a gateway decides who reviews its upgrades, as for any package that sees every key.

**Your own adapter or a gateway?** Both, often: the hotel's code depends on `DeskModel`, never on LiteLLM, so LiteLLM is one adapter that can be swapped out like the others. It earns its place for many providers and quick changes; the hand-written adapters of step 7.1 earn theirs where a provider's own features, fields and errors matter.

## Check questions

```question
id: prefix
prompt: Why does model_id always put the provider in front of the model's name?
options:
  - Because LiteLLM charges less with a prefix
  - Because the prefix tells LiteLLM which provider to call, and a model it does not know by name has no other way to say it
  - Because the provider's API needs it
answer: Because the prefix tells LiteLLM which provider to call, and a model it does not know by name has no other way to say it
explanation: >-
  LiteLLM can guess for a model it knows, and refuses one it does not. Putting the prefix in from the settings never
  relies on the guess.
```

```question
id: openai-shaped
prompt: An Anthropic model is overloaded behind LiteLLM. What does LiteLLM raise?
options:
  - anthropic.OverloadedError
  - One of LiteLLM's errors, which are kinds of the OpenAI SDK's errors
  - Nothing, it retries for ever
answer: One of LiteLLM's errors, which are kinds of the OpenAI SDK's errors
explanation: >-
  The gateway translates errors into OpenAI's hierarchy, whatever the provider. litellm_errors turns them into
  DeskError, so the hotel's code never depends on that translation.
```

```question
id: mock
prompt: What does mock_response do?
options:
  - It sends the request and replaces the answer
  - It makes LiteLLM build the reply, or raise the error, itself, without sending anything
  - It records a real reply for later
answer: It makes LiteLLM build the reply, or raise the error, itself, without sending anything
explanation: >-
  No network, no key and no cost, like the recorded replies of the other adapters, so the same contract runs on it.
```

```question
id: pin
prompt: Why is LiteLLM pinned exactly, with a hash for every file?
options:
  - Because newer releases are slower
  - Because compromised releases of it have been published, and an exact pin with hashes installs only the files that were checked
  - Because uv requires it
answer: Because compromised releases of it have been published, and an exact pin with hashes installs only the files that were checked
explanation: >-
  A loose version range would install whatever the newest release is, good or bad. The lock's hashes make pip refuse
  any other file.
```

## Hands-on

`main.py` holds the interface and step 7.2's contract, unchanged, `check_finish`, the `stream` method, and `SCENARIOS`, which plays step 7.2's scenarios with `mock_response`. Read `test_main.py` first, then write four functions:

- `model_id(provider, model)`, the provider in front;
- `litellm_errors(provider)`, LiteLLM's errors as ours;
- `LiteLLMDesk.triage` and `LiteLLMDesk.draft`.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/74   # this step's folder: 74 is step 7.3
python main.py
```

It drafts a reply through LiteLLM's mock, and runs step 7.2's contract against the LiteLLM adapter.

## Recap and next

LiteLLM is one more adapter: the provider always in front of the model's name, its OpenAI-shaped replies and errors turned into the hotel's own, tested with `mock_response`, held to the same contract, and pinned exactly with hashes. **Next:** step 7.4 runs the interface on a free local model with Ollama, and measures what a small model does worse.
