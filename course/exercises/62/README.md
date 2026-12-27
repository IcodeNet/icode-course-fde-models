# A cost ledger from `usage`

## Concept

Step 6.1 stops a request that is too big before it is sent. Every request that is sent still costs money, and nobody at the hotel can say how much the assistant cost yesterday, or which model cost the most. Every reply already says what it used, in `usage`; step 5.6 writes the counts into a log line. This step turns them into money: a **ledger** with one entry per reply, priced from a list the hotel keeps in a file.

## Theory

**Four kinds of token, four prices.** A provider can charge each kind of token at its own price: input read fresh, input written to the prompt cache (step 6.4), input read from it, and output. How much each costs is on the provider's pricing page, and is not stated here. So a reply's cost is four products, not one:

| Kind | Messages API (`usage`) | Responses API (`usage`) |
|---|---|---|
| fresh input | `input_tokens` | `input_tokens` minus both counts below |
| written to the cache | `cache_creation_input_tokens` (or None) | `input_tokens_details.cache_write_tokens` |
| read from the cache | `cache_read_input_tokens` (or None) | `input_tokens_details.cached_tokens` |
| output | `output_tokens` | `output_tokens` |

The two APIs count input differently, and the mistake is easy to make both ways. In the Messages API the three input counts do not overlap, and the total input is their sum (step 1.1). In the Responses API `input_tokens` is already the total, and `input_tokens_details` breaks it down (anthropic 2.25.0's `types/usage.py` and openai 3.76.1's `types/responses/response_usage.py`, quoted in `tests/test_sdks.py`). `Tokens` holds each kind once, whatever the provider, so the ledger prices both the same way. Charging cached tokens at the full price, or counting OpenAI's cached tokens twice, gives a bill that is wrong every day, quietly.

**Prices are data.** Providers state prices per million tokens, per model, and change them. So the prices live in `prices.json`, read by `load_prices` into Pydantic models (`Price`, `Prices`) that refuse a missing or extra field, and nothing in the code knows a number. The prices in this step are **invented**, in an invented currency called credits: the real ones are on each provider's pricing page, and a team copies them into the file with the date it read them. A model the list does not name raises `UnknownPrice`: a reply priced at zero would hide a model nobody meant to use.

**Exact money.** `cost` works in `Decimal`, so that a million entries of a few millionths each still add up exactly; a `float` cannot hold 0.1 exactly, and its errors add up.

**One entry per reply.** `Ledger.record` reads which provider answered from the type of the reply, which model from `reply.model` (the model that answered, which step 5.5's fallback can change), the request id from `_request_id` (step 1.1), and prices the tokens. `total` and `by_model` add the entries up. Step 6.3 reads the same ledger to keep a budget, and the capstone (step 8.6) keeps one per day.

## Check questions

```question
id: cached-price
prompt: A Messages API reply read 1,800 tokens from the cache. At which price are they charged?
options:
  - The input price, like any input
  - The cache-read price, from the price list
  - Nothing, because they were cached
answer: The cache-read price, from the price list
explanation: >-
  Each kind of token has its own price in the list. Charging cached tokens at another kind's price gives a wrong
  bill; leaving them out understates it.
```

```question
id: openai-input
prompt: A Responses API reply has input_tokens 2,000 and cached_tokens 1,800. How many tokens were read fresh?
options:
  - "2,000"
  - "200"
  - "3,800"
answer: "200"
explanation: >-
  In the Responses API input_tokens is the whole input, and input_tokens_details breaks it down. In the Messages API
  the counts do not overlap, so the same numbers would mean something else.
```

```question
id: prices-in-file
prompt: Why are the prices in prices.json and not in the code?
options:
  - Because JSON is faster
  - Because providers change prices, and a new price should be a change of data, checked and dated, not of code
  - Because the SDK reads the file
answer: Because providers change prices, and a new price should be a change of data, checked and dated, not of code
explanation: >-
  The price list is the hotel's record of what it believes it pays. The tests pass their own list, which shows that
  nothing in the code knows a number.
```

```question
id: unknown-model
prompt: A reply comes from a model the price list does not name. What does Ledger.record do?
options:
  - Charges it as zero
  - Raises UnknownPrice and adds nothing
  - Charges it at the most expensive price
answer: Raises UnknownPrice and adds nothing
explanation: >-
  A zero hides the model from the bill. An error makes someone add its price, or find out why it answered.
```

## Hands-on

`main.py` holds `Price`, `Prices`, `load_prices`, `Tokens`, `Entry`, `UnknownPrice`, `recorded_reply` (one recorded reply, through its own SDK) and the `Ledger` with `total` and `by_model`. Read `test_main.py` first, then write four functions:

- `anthropic_tokens(usage)` and `openai_tokens(usage)`, each kind of token once;
- `cost(tokens, price)`, exactly, per million tokens;
- `Ledger.record(reply)`, one priced entry, or UnknownPrice.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/62   # this step's folder: 62 is step 6.2
python main.py
```

It prices four replies, one of which writes the cache and one of which reads it, and prints the total and the total per model.

## Recap and next

Each reply's tokens, each kind once, priced from a list kept as data, exactly, with the request id beside the cost. **Next:** step 6.3 keeps budgets per call, per guest and per day from the same prices, and decides before a call whether it may run.
