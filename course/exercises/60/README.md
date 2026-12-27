# Counting tokens before you send

## Concept

Module 5 keeps the assistant answering: retries, a deadline, a fallback, and one log line per call with the tokens it used. Every one of those tokens is paid for, and the log line counts them only after the call. A request that is far too big (a guest who pastes a whole document, a loop that keeps adding history) is paid for in full before anyone sees the count, or it fails because the model cannot read that much. This module measures and limits what calls cost. It starts with the cheapest check of all: count a request's tokens **before** it is sent, and refuse one that is too big.

## Theory

**A token is the provider's unit, not a character.** Models read text as tokens, pieces of words, and every price and every limit is in tokens. How text splits into tokens depends on the model, so a rule such as "four characters a token" is a guess, and how far off it is changes with the model, the language and the kind of text. The tests make the point with an invented count: the request here is 105 characters, which that rule would call 26 tokens, and the recorded count is 41. Only the provider's count is the one its limits and prices use.

**Each provider counts for you.** Both SDKs can count a request without running it:

| | Anthropic | OpenAI |
|---|---|---|
| Method | `client.messages.count_tokens(model=..., system=..., messages=...)` | `client.responses.input_tokens.count(model=..., instructions=..., input=...)` |
| Endpoint | `POST /v1/messages/count_tokens` | `POST /v1/responses/input_tokens` |
| Reply | `MessageTokensCount`, with `input_tokens` | `InputTokenCountResponse`, with `input_tokens` |

(anthropic 2.25.0 and openai 3.76.1, checked in `tests/test_sdks.py`.) Send exactly what the real request would send, the same model, system and messages, because the count is of that request. The count is the provider's figure before the call; what is billed is the reply's own `usage` (step 6.2), which can differ a little, so a team treats the count as a close estimate and keeps the cap well above what a normal request needs. Nothing is generated, so there is no `max_tokens`. A count is itself a request, with a round trip; it is worth it where a request can grow, and a team that sends the same small prompt every time can skip it.

**Two limits, the smaller wins.** A model can read only so much at once: its input window. Anthropic's `client.models.retrieve(model)` gives it as `max_input_tokens`, which can be missing (`None`) when the provider does not say. The hotel also sets a cap of its own, `INPUT_CAP` (8,000 tokens here), far above what a guest message and the instructions need: a request over it is a mistake to stop, not to pay for. `size_check` takes the smaller of the two, says which one a request is over, and keeps to the cap alone when the window is unknown. The windows in `recorded.json` are invented; a real model's window is on its provider's model page and in `models.retrieve`.

**Refused before it is sent.** `checked_draft` counts, reads the window, judges, and only then sends the real request. A request that does not fit never reaches `/v1/messages`, so it costs one count and nothing more. The input tokens are what the request sends; the reply adds up to `max_tokens` more (step 1.1), which step 6.3 limits from a budget.

## Check questions

```question
id: chars-not-tokens
prompt: Why does size_check not estimate tokens as the number of characters divided by four?
options:
  - Because characters are slower to count
  - Because tokens depend on the model's own way of splitting text, so a rule of thumb can be far off; the provider counts the real request
  - Because the provider charges by character
answer: Because tokens depend on the model's own way of splitting text, so a rule of thumb can be far off; the provider counts the real request
explanation: >-
  The tests' request is 105 characters, which the rule calls 26 tokens; the recorded count is 41. Limits and prices are
  in the provider's tokens, so the check uses the provider's count.
```

```question
id: what-to-count
prompt: What should count_anthropic send to messages.count_tokens?
options:
  - Only the guest's text
  - The same model, system and messages as the real request
  - The real request with max_tokens
answer: The same model, system and messages as the real request
explanation: >-
  The count is of a request. The system prompt and the framing are tokens too, and the model decides how the text
  splits. Nothing is generated, so there is no max_tokens.
```

```question
id: smaller-limit
prompt: The model's window is 4,000 tokens and the hotel's cap is 8,000. A request has 5,200. What happens?
options:
  - It is sent, because it is under the cap
  - It is refused as too big for the model's window, and never sent
  - It is sent with a smaller max_tokens
answer: It is refused as too big for the model's window, and never sent
explanation: >-
  The limit is the smaller of the two. The reason names the window, so a person knows it is the model, not the
  hotel's setting.
```

```question
id: no-window
prompt: models.retrieve gives max_input_tokens as None. What limit does size_check use?
options:
  - No limit
  - The hotel's cap
  - Zero, so every request is refused
answer: The hotel's cap
explanation: >-
  An unknown window is not an unlimited one. The cap still stops a request that is a mistake.
```

## Hands-on

`main.py` holds the settings, `Size` and the recorded clients for both providers, which keep every request they receive. Read `test_main.py` first, then write four functions:

- `count_anthropic(client, system, text)` and `count_openai(client, instructions, text)`, each provider's count of the request;
- `size_check(input_tokens, window, cap)`, the smaller limit and the reason;
- `checked_draft(client, system, text, cap)`, count, judge, and send only what fits.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/60   # this step's folder: 60 is step 6.1
python main.py
```

It drafts a reply to a short message, then refuses one over the cap after two requests: a count and the model's information.

## Recap and next

Count a request's tokens with the provider's own endpoint, take the smaller of the model's window and the hotel's cap, and refuse what does not fit before it is sent. **Next:** step 6.2 prices the tokens every reply did use, in a ledger.
