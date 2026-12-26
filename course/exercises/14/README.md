# Recorded replies: record once, replay for ever

## Concept

Steps 1.1 and 1.2 replay replies that were written by hand in the providers' shapes. That proves the code reads the shapes we thought of. A real model sends shapes we did not think of: a block we did not expect, a usage field we did not know, a stop reason we have not met. The answer is to record a real reply once, then replay it in every test after that, offline and for free.

A real exchange carries more than the answer. The request carries your key. The reply carries the provider's ids for your request and your organisation, sometimes a cookie, and the guest's own words, which the model often repeats ("Hello Ada!"). A recording is committed to git and kept for ever, so it is scrubbed before it is saved. This step builds the recorder that scrubs, the replayer that answers tests from recordings and refuses anything else, and a report of every credential and setting the SDKs could find on this computer, because a recorder must know which one it is about to use.

## Theory

**What a real exchange carries, and what a recording keeps.**

| Part | Example | In the recording |
|---|---|---|
| Request headers | `authorization: Bearer <key>` (both SDKs), the SDK and Python versions | Never saved, none of them |
| Request body | the model, the instructions, the guest's message | Saved, cleaned: ids made synthetic, the guest's name replaced |
| Reply headers | `request-id` (Anthropic) or `x-request-id` (OpenAI), `anthropic-organization-id`, `set-cookie` | Only `content-type`, and the request id under its own name with a synthetic value |
| Reply body | `msg_01Hx…`, `resp_68a1…`, `toolu_01…` and the answer | Saved, cleaned the same way |

Two rules make it safe:

- **Keep a list of what to keep, not of what to drop.** A provider can add a header tomorrow. A recorder that drops `set-cookie` and `authorization` saves the new header; a recorder that keeps only `content-type` and the request id does not.
- **Make ids synthetic, and keep them consistent.** Every value of a key named `id` or ending in `_id`, at any depth, becomes `<prefix>_acme_recorded_<number>`: `msg_01Hx…` becomes `msg_acme_recorded_02`. Only the APIs' own prefixes (`msg`, `resp`, `req`, `toolu` and a few more, in `ID_PREFIXES`) are kept; any other prefix could be personal (`Ada_42`), so it becomes `id`. An id in the URL path, as in `GET /v1/responses/resp_01`, gets the same synthetic id as in the bodies. The same real id always gets the same synthetic one, so a conversation still links up: a reply's `id` and the next request's `previous_response_id` (step 1.4) stay equal.

Personal data is replaced with a stand-in the recorder is given (`"Ada"` becomes `"Guest"`), in the request and in the reply, so the recording still reads naturally. Stand-ins replace the literal text only: a value that the provider sends encoded (in base64, URL-encoded or as escaped characters) is not recognised. Stand-ins also match the exact case only (`Ada`, not `ADA`), and a name inside an object's key, or in a path segment that does not start with one of `ID_PREFIXES`, is kept as it is: the recorder narrows the risk, and you still read every recording before you share it. Last, the recorder looks for anything shaped like a key, with the same pattern as the repository's own tests, and refuses to return a recording that holds one.

**Replaying.** `replayer(recordings)` returns a handler for `httpx2.MockTransport`, the same kind of fake as [step 3.2 of course 1](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/32/README.md) builds with `httpx.MockTransport`. A request gets the reply of the first unused recording with the same method, URL path and JSON body. A request with no recording raises `NoRecording`, and never answers with some other reply: a replayer that answers anything lets a test pass while the code sends a request nobody recorded. Its message names the method and path only, because the body can hold a guest's words. The Anthropic SDK wraps an error raised in the transport in its own `APIConnectionError`, with the replayer's error as its `__cause__`; the OpenAI SDK lets the replayer's error through as it is (`tests/test_sdks.py` checks both). A client with the SDK's default retries would send the request again first, so a replay client passes `max_retries=0`.

**Where the SDKs find credentials.** Step 0.1 reports two keys. The SDKs look in more places. anthropic 2.25.0 takes the first of these (its `Anthropic` class describes the order):

1. A credential passed in code: `api_key=`, `auth_token=`, `credentials=`, `config=` or `profile=`. When one is passed, the SDK looks for no other key, token or profile. It still reads other settings from the environment (below).
2. `ANTHROPIC_API_KEY`, then `ANTHROPIC_AUTH_TOKEN`.
3. `ANTHROPIC_PROFILE`, which names a saved profile in `<config folder>/configs/<profile>.json`.
4. Workload identity federation: `ANTHROPIC_FEDERATION_RULE_ID` and `ANTHROPIC_ORGANIZATION_ID`, with `ANTHROPIC_IDENTITY_TOKEN` or `ANTHROPIC_IDENTITY_TOKEN_FILE`.
5. The active saved profile: the one named in `<config folder>/active_config`, or `default`.

The config folder is `ANTHROPIC_CONFIG_DIR` when it is set, otherwise `~/.config/anthropic` on Linux and macOS and `%APPDATA%\Anthropic` on Windows. openai 3.76.1 reads `OPENAI_API_KEY`, and also `OPENAI_ADMIN_KEY`, **even when you pass `api_key` in code**: it keeps it on the client as `admin_api_key`, and sends it only when there is no API key, to the endpoints that accept an admin key (`tests/test_sdks.py` checks both SDKs).

**Settings that matter as much as a key.** Even with a key passed in code, both SDKs read more from the environment. `ANTHROPIC_BASE_URL` and `OPENAI_BASE_URL` say where requests go, and so where your key goes. `ANTHROPIC_CUSTOM_HEADERS` and `OPENAI_CUSTOM_HEADERS` add headers to every request, and an `Authorization` line in them replaces the key you passed: `tests/test_sdks.py` shows both SDKs sending `Bearer ambient` from the variable instead of the key in code. Anthropic's SDK also reads `ANTHROPIC_WEBHOOK_SIGNING_KEY`, and OpenAI's reads `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID` (sent with every request) and `OPENAI_WEBHOOK_SECRET` (`_client.py` and `lib/_client_auth.py`). So:

- every client in a test gets an explicit fake key and a fake transport, and `tests/test_steps.py` flags one that does not;
- the recorder passes its key in code, so no other key, token or profile is picked up by surprise, reads only `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`, and only for a paid recording you start; it passes the provider's public address in code, so a `*_BASE_URL` variable cannot send the key elsewhere; and it records nothing while a `*_CUSTOM_HEADERS` variable is set;
- `credential_report` lists every credential and setting the SDKs could find, so you know what is on the computer before you record. It never shows a key or a token; it names a saved profile, never what is in it.

**Record for free with Ollama.** [Ollama](https://ollama.com/download) runs a model on your own computer. Install it, then run `npm run local-model` in the `course` folder: it checks that Ollama runs, starts it if it is installed and stopped, and downloads the course's model, llama3.2 (about 2 GB, once). If Ollama is missing, it prints how to install it, and installs nothing itself. Ollama answers the Anthropic Messages API and the OpenAI API on its own port ([Anthropic compatibility](https://docs.ollama.com/api/anthropic-compatibility), [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)), so the same SDK code records from it with a `base_url` and the placeholder key `ollama`. A recording from a small local model shows the real shape of a reply, not the quality of a frontier model's answer.

**What a paid recording costs.** `python main.py anthropic` or `python main.py openai` sends one request: the short instructions and the invented guest message (well under 100 input tokens) and a reply of at most 100 output tokens. The provider charges those tokens at its own price for the model. Prices change, so check the current price on the provider's pricing page before you run it ([OpenAI pricing](https://openai.com/api/pricing/); Anthropic's is on its own site), and check that the model named in `main.py` is current ([Anthropic models](https://platform.claude.com/docs/en/about-claude/models/overview), [OpenAI models](https://developers.openai.com/api/docs/models)). This course states no price, because it would go out of date. Nothing is created that keeps running: there is nothing to shut down, and the OpenAI request sends `store=False`, so the reply is not kept for later retrieval. Your provider's usage page shows the one request.

## Check questions

```question
id: allow-list
prompt: A provider starts sending a new reply header, x-acme-account, with your account's id. Which recorder keeps it out of the recording?
options:
  - One that drops authorization, set-cookie and the organisation header
  - One that keeps only content-type and the request id, with a synthetic value
  - Neither, because headers are never saved
answer: One that keeps only content-type and the request id, with a synthetic value
explanation: >-
  A list of headers to drop cannot know tomorrow's headers. A list of headers to keep saves nothing new without a
  decision. Reply headers are saved, so a test can read the request id, which is why the list matters.
```

```question
id: consistent-ids
prompt: Why must the same real id always become the same synthetic id?
options:
  - So that the recording file is smaller
  - So that a reply's id and a later request's previous_response_id still match when the conversation is replayed
  - Because the SDK refuses ids it has seen twice
answer: So that a reply's id and a later request's previous_response_id still match when the conversation is replayed
explanation: >-
  A replayed conversation sends the synthetic id it received back in its next request. If the recorder had given that
  id two different stand-ins, the replayer would find no recording for the second request.
```

```question
id: replayer-refuses
prompt: The code under test starts sending a different model name. What should the replayer do?
options:
  - Answer with the first recording, so the test keeps passing
  - Refuse, because no recording matches that request
  - Send the request to the real provider
answer: Refuse, because no recording matches that request
explanation: >-
  A recording answers the request it was made for. Answering a different request hides the change from the tests,
  and calling the provider would cost money and need a key. Record again on purpose when the request changes.
```

```question
id: admin-key
prompt: A test builds openai.OpenAI(api_key="test-key-not-real", http_client=fake), and OPENAI_ADMIN_KEY is set on the computer. What does openai 3.76.1 do with the admin key?
options:
  - 'Nothing: an explicit api_key stops it reading the environment'
  - It reads it into client.admin_api_key, and sends it only when there is no API key, to endpoints that take an admin key
  - It sends it with every request instead of the API key
answer: It reads it into client.admin_api_key, and sends it only when there is no API key, to endpoints that take an admin key
explanation: >-
  Unlike the Anthropic SDK, the OpenAI SDK reads OPENAI_ADMIN_KEY whether or not a key is passed. With the fake
  transport nothing leaves the computer, which is why every test client gets both a fake key and a fake transport.
```

## Hands-on

`main.py` holds the constants, `Scrubber.synthetic_id`, `config_dir`, `RecordingTransport`, `live_client` and `record`. Write four pieces, and read `test_main.py` first:

- `Scrubber.clean(value)` makes every id synthetic and replaces every personal value, at any depth.
- `Scrubber.recording(request, response)` builds one recording: the request without its headers, the kept reply headers, and both bodies cleaned; and refuses one that still holds anything like a key.
- `replayer(recordings)` answers each request from its own recording, once, and refuses anything else.
- `credential_report(env, home)` lists each credential and setting the SDKs could find, in the order its docstring gives, never showing a key or a token.

Press **Run tests**. Red at the start is normal; the tests for `live_client` pass from the start, because it is given. Some starter failures show as `anthropic.APIConnectionError`: the recorder runs inside the transport, and the SDK wraps its error, so look for `Not implemented` further down the chained traceback.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/14   # this step's folder: 14 is step 1.3
python main.py            # the credential report only: nothing is sent
python main.py ollama     # optional and free: records one reply from llama3.2 into my-recording.json
```

Read `my-recording.json` before you copy it anywhere: the recorder makes mistakes rare, not impossible. It goes to its own file, so this step's tests keep their own `recorded.json`.

## Recap and next

You record a real reply once, keep nothing that names your key, your account or your guest, replay it so that a test fails when the request changes, and know every credential and setting the SDKs could find, including the ones that apply even over a key in code. **Next:** step 1.4 holds a conversation, and compares sending the whole history yourself with letting the provider keep it.
