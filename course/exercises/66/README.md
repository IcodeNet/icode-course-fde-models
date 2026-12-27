# Prompt caching

## Concept

Step 6.3 keeps every call inside a budget, and the budget runs out faster than it should, because most of every request is the same. The hotel's instructions and its information pack (breakfast times, check-out, the pool) go out with every guest message, and they are much longer than the message. Each call pays for them again. **Prompt caching** lets the provider keep that shared beginning of a request, so a later request that starts the same way reads it from the cache, at a lower price, instead of paying for it fresh.

## Theory

**A cache of the beginning, not of the answer.** The provider caches a **prefix**: the request from its start up to a point. A later request that begins with exactly the same prefix reads it from the cache; the rest of the request, and the reply, are new every time. So the order of a request matters: what never changes first, what changes last. Anything that changes inside the prefix (a date, a guest's name, a different model) makes it a different prefix. anthropic 2.25.0 names the reasons a prefix could not be reused: `system_changed`, `tools_changed`, `messages_changed`, `model_changed` (`types/cache_miss_*.py`).

**Anthropic: you mark where the prefix ends.** A content block can carry `"cache_control": {"type": "ephemeral"}`, which the SDK describes as "a cache control breakpoint at this content block"; its `ttl` is `5m` or `1h`, `5m` by default (`CacheControlEphemeralParam`). `anthropic_request` sends the system prompt as two blocks, the instructions and then the information, and marks only the information block, the last part that is the same in every call. The guest's message comes after it, with no marker. The SDK also has a top-level `cache_control`, which "automatically applies a cache_control marker to the last cacheable block in the request": in a request whose last block is the guest's message, that marks the one part that changes every call.

**OpenAI: automatic, and you keep the prefix steady.** In openai 3.76.1, `prompt_cache_options` says that "by default, OpenAI automatically chooses one implicit cache breakpoint", for `gpt-5.6` and later models, with a `ttl` of `30m` by default; explicit breakpoints are optional. So `openai_request` adds no marker. It keeps the prefix the same: the pack as the first message of `input`, with the role `developer`, and the guest's words as the `user` message after it. OpenAI's caching guide is reported (not checked for this course) to say that newer models do not cache the top-level `instructions` field. The course puts the pack at the start of `input`, which the implicit breakpoint covers either way, so the code does not depend on that report. And it sends one `prompt_cache_key` for every front-desk call, which the SDK describes as "used by OpenAI to cache responses for similar requests to optimize your cache hit rates"; a key per guest would spread one shared prefix over many.

**Reading what happened.** Both replies say how their input met the cache, with the counts of step 6.2:

| | written to the cache | read from it | read fresh |
|---|---|---|---|
| Messages API | `cache_creation_input_tokens` | `cache_read_input_tokens` | `input_tokens` |
| Responses API | `input_tokens_details.cache_write_tokens` | `input_tokens_details.cached_tokens` | `input_tokens` minus both |

`cache_use` reads them into one `CacheUse`. In the recordings, the first call writes 2,400 tokens and the second reads them: 99% of its input from the cache. `saving` compares the cost with what the same input would cost read fresh, with invented prices in which writing costs a little more than input and reading much less. The first call can cost more, and the saving comes from the calls after it, within the cache's lifetime. How much each provider charges to write and read the cache, and whether it has a shortest prefix it will cache, are on its pricing and caching pages, and are not stated here; the reply's own counts show whether anything was written or read.

## Check questions

```question
id: marker-place
prompt: Where does anthropic_request put the cache_control marker?
options:
  - On the guest's message, because it is the newest
  - On the information block
  - On every block
answer: On the information block
explanation: >-
  The cache holds a prefix up to the marked block. Marking the part that changes would make the prefix different
  in every call, and nothing would be read back.
```

```question
id: top-level
prompt: Why does anthropic_request not use the top-level cache_control parameter?
options:
  - Because the SDK does not have it
  - Because here it would mark the guest's message
  - Because it costs more
answer: Because here it would mark the guest's message
explanation: >-
  The SDK describes it as applying a marker to the last cacheable block. That suits a request whose end is shared,
  not one that ends with the part that changes.
```

```question
id: openai-order
prompt: For OpenAI, in what order does openai_request send the pack and the guest's words?
options:
  - The guest's words first, so the model reads them first
  - The pack first, then the guest's words, so every request begins the same way
  - In any order, because OpenAI finds the shared part itself
answer: The pack first, then the guest's words, so every request begins the same way
explanation: >-
  OpenAI chooses the breakpoint itself, but a cache is of a prefix: only a request that starts with the same text
  can reuse it. The code's part is the order.
```

```question
id: first-call
prompt: In the recordings, the first call writes 2,400 tokens to the cache and saves nothing. When does caching pay?
options:
  - Never
  - On the calls after it that begin the same way, within the cache's lifetime
  - Only on the first call
answer: On the calls after it that begin the same way, within the cache's lifetime
explanation: >-
  Writing the cache is paid once; each later call within its lifetime reads it at the cache-read price. A prefix used
  once is not worth caching.
```

## Hands-on

`main.py` holds the settings, `Pack` and the hotel's `PACK`, `Price`, `CacheUse` and the recorded clients for both providers. Read `test_main.py` first, then write four functions:

- `anthropic_request(pack, text)`, the request with one marker on the information block;
- `openai_request(pack, text)`, the pack in a developer message first, and one cache key;
- `cache_use(reply)`, how a reply's input met the cache, for either provider;
- `saving(use, price)`, what caching saved on one reply.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/66   # this step's folder: 66 is step 6.4
python main.py
```

It sends two guest messages: the first writes the cache, and the second reads it.

## Recap and next

Cache the part every call shares: the same prefix first and the guest's words last, one marker on the last shared block for Anthropic, the pack in a leading developer message and one key for OpenAI, and the cache counts read from `usage`. **Next:** step 6.5 sends work that nobody waits for, the overnight re-triage, as one batch.
