# Recap: what we learned

Module 6 measures and limits what the assistant costs: it counts a request before it is sent, prices every reply in a ledger, keeps budgets per call, per guest and per day, pays less for the part every call shares with prompt caching, and sends work nobody waits for as one batch. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 6.1 · Counting tokens before you send

- **The problem.** A request that is far too big is paid for, or fails, before anyone sees its size; characters are not tokens.
- **Our approach.** Each provider's own count (`messages.count_tokens`, `responses.input_tokens.count`), the smaller of the model's input window and the hotel's cap, and a refusal before the request is sent.
- **In production?** Yes, where a request can grow: pasted documents, long histories, tool results.

### 6.2 · A cost ledger from `usage`

- **The problem.** Nobody can say what yesterday cost, or which model cost most.
- **Our approach.** One entry per reply: fresh input, cache writes, cache reads and output, each counted once for both APIs, priced exactly from a price list kept as data, with the request id.
- **In production?** Yes, in the database, with the price list dated and checked against the providers' pages.

### 6.3 · Budgets per call, per guest and per day

- **The problem.** A ledger only adds up; it cannot stop a loop or a guest who sends forty messages.
- **Our approach.** The tightest of three budgets, named; `max_tokens` from the money left, an estimated cap; shorten, then switch to a cheaper model, then refuse; decided before the call, the real cost recorded after it, and a reply cut off at its limit handed to a person.
- **In production?** Yes, shared by every worker, with the check and the spend in one transaction.

### 6.4 · Prompt caching

- **The problem.** Every call pays again for the hotel's long instructions and information pack.
- **Our approach.** The same prefix first and the guest's words last; one `cache_control` marker on the last shared block for Anthropic; for OpenAI the pack first, in a leading developer message, and one `prompt_cache_key`; the cache counts read from `usage`.
- **In production?** Yes, watched: a share of input read from the cache that falls is a reason to look, not proof of one cause. The shared prefix may have changed, longer guest messages may make the shared part a smaller share, or calls may come further apart than the cache's lifetime.

### 6.5 · Batches for work that can wait

- **The problem.** Work nobody waits for, such as the overnight re-triage, still goes out as single calls made at once.
- **Our approach.** One batch with each message's own id, polled with a limit, results read back by custom id, never by position, from every file the provider writes, and every failed, cut-off or missing item kept for a person.
- **In production?** Yes, for nightly and weekly jobs, never for a guest's message.

**In the capstone.** Step 8.6, coming soon, puts these limits in one place, in settings, with the ledger kept per day, for the Acme Riverside Hotel's guest message assistant: the first version of [Hotels 1](https://github.com/IcodeNet/icode-hotel-guest-assistant), the guest message assistant of iCode's hotels portfolio. Its tests are to include a budget that must hold when step 5.5's fallback answers.

## Check questions

```question
id: recap-tokens
prompt: Which count does the hotel trust for a request's size?
options:
  - The number of characters divided by four
  - The provider's own count of the exact request
  - The number of words
answer: The provider's own count of the exact request
explanation: >-
  Limits and prices are in the provider's tokens, and the request's framing counts too.
```

```question
id: recap-openai-input
prompt: In the Responses API, are cached_tokens part of input_tokens?
options:
  - Yes, input_tokens_details is a breakdown of input_tokens
  - No, they are counted separately, as in the Messages API
answer: Yes, input_tokens_details is a breakdown of input_tokens
explanation: >-
  So the fresh input is what is left once the cached and written tokens are taken away. In the Messages API the three
  counts do not overlap.
```

```question
id: recap-budget
prompt: In your own words, why does a budget set max_tokens, and not only refuse a call?
answer: >-
  Because the input can be counted before the call and the output cannot, but it cannot be longer than max_tokens.
  Setting max_tokens from the money left keeps the call's estimated cost inside the budget, and lets a tight budget
  shorten the reply before it switches model or refuses; a reply cut off at that limit goes to a person.
explanation: >-
  A refusal is the last of three choices; a shorter reply or a cheaper model often still serves the guest.
```

```question
id: recap-batch
prompt: Why are batch results matched by custom_id?
options:
  - Because it is faster
  - Because results may come in any order, and matching by position would give one guest's answer to another's message
  - Because the batch has only one result
answer: Because results may come in any order, and matching by position would give one guest's answer to another's message
explanation: >-
  The SDK says so in its own types. The custom id is the hotel's own id for each message.
```

## Further reading

- Anthropic: [token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting), [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) and [batch processing](https://platform.claude.com/docs/en/build-with-claude/batch-processing), the pages the pinned SDK links to.
- OpenAI: [prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) and [batch](https://developers.openai.com/api/docs/guides/batch), the pages the pinned SDK links to.
- Each provider's pricing page, for the prices the course leaves to them: what each kind of token, a cache write, a cache read and a batch request costs.
- Step 5.6's log line, which records the tokens this module prices.
