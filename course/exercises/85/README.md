# Limits in one place

## Concept

Steps 8.1 to 8.5 build an assistant that answers safely. None of them says how long a guest waits, what happens when the provider is overloaded, or what a day of messages costs. Modules 5 and 6 answer each of those questions in its own step, each with its own constants. A hotel that runs the assistant needs them together, in one place it can read and change, and applied to every call in the same order. This step puts the limits in one settings class, moves the model calls onto the async clients, and writes the one function that keeps a draft inside all of them at once.

## Theory

**One settings class.** `Limits` (given) is a pydantic-settings class, as step 5.5's `Settings` is, read from variables such as `ACME_DESK_DEADLINE_SECONDS`; `ACME_DESK_FALLBACK_PROVIDER=none` turns the fallback off. It holds who answers and who falls back (step 5.5), the deadline and the least time worth starting a call with (step 5.4), the reply's length and the shortest reply worth paying for (step 6.3), the budgets per call, per guest per day and per day (step 6.3), the cache key (step 6.4) and the overnight batch's poll limit (step 6.5). Nothing below writes a number of its own: the tests set `ACME_DESK_MAX_TOKENS` and see it in the request. The batch's code is step 6.5's and is not repeated here; its limit sits here so that it changes in the same place as the others. This step does not pace calls by the rate-limit headers: step 5.3's `read_limits` and `wait_before` read those limits from each reply, with only the header names as settings, so pacing adds no number to this class.

**The order, in `draft_within`.** For the primary, and then for the fallback:

1. **The budget, at this model's price.** `left_for` gives the tightest budget left (step 6.3); `affordable_tokens` pays the estimated input first, then the replies of the round. A look-up round is two requests (step 8.3), so the plan pays for two replies of `max_tokens` each. Below `least_tokens`, a person answers, and no call is made.
2. **The time left.** One `Deadline` for the whole answer, made once (step 5.4). Below `least_seconds`, a person answers.
3. **The hold.** The most this round can cost, `planned_cost`, goes into the ledger as a `Spend` with no request ids before the call, so another draft that runs at the same time plans against what is left after it. A service answers many guests at once, and each call awaits its provider: without the hold, two drafts could each see the same 0.01 credits left and each plan to spend most of it.
4. **The call**, inside `asyncio.timeout(<the time left>)`, so a call that hangs is stopped at the deadline (step 5.4).
5. **The outcome.** When the call ends, whatever happens, the hold comes out of the ledger, and what was really spent goes in: every response that came back, priced from its `usage` by the model it names (steps 6.2 and 6.3), with its request ids. The adapters add each response to a list as soon as it arrives, so a round whose look-up came back and whose second request then failed or timed out still records the first request's cost. An overloaded primary goes on to the fallback (step 5.5); a timeout, a refusal or any other error goes to a person. Each call that ends writes one log line (step 5.6), with no guest text; a call whose task is cancelled from outside writes none.

**Why the fallback gets a plan of its own.** The first plan was made at the primary's price. The fallback is often another provider, and its price can be higher. With 0.0091 credits left, the primary may write two replies of 300 tokens, and the fallback, at its own price, two of 128. Reusing the primary's 300 would plan to spend 0.0146 credits, over the budget, on exactly the day the hotel is busiest. The same goes for the time: the fallback gets what is left of the deadline, not a deadline of its own, so a primary that took 7.5 of 8 seconds to fail leaves no time for a fallback. The money works the same way: the call budget is for the whole draft, so what the primary already paid (a look-up that came back before its second request failed) comes off it before the fallback is sized, and the two together still plan within one call's budget.

**What the plan cannot know.** `input_tokens_estimate` is an upper estimate of a round's input, from the settings: the instructions, the guest's turn and the look-up's passages. Step 6.1 counts the input of one request exactly before it is sent; a round's second request carries passages that do not exist until the first reply asks for them, so the plan uses the estimate, and the ledger records the real cost. If real rounds come in above the estimate, the budget can be overrun by that difference: the hotel raises the estimate, and the ledger shows when.

**The async clients.** The adapters (given) are step 8.3's on `AsyncAnthropic` and `AsyncOpenAI` (step 4.3), with the instructions marked for the cache on the Messages API and one `prompt_cache_key` on the Responses API (step 6.4). With the pack out of the instructions, the shared prefix is short; whether a provider caches a prefix that short is open, as step 6.4 says, so the step relies on no saving. This step has no routes: the tests drive the async functions with `asyncio.run`. In a service, the route that calls them is an `async def` route that awaits them, as step 4.3's route is, and step 4.3 shows how a stream closes when the screen goes away.

## Check questions

```question
id: one-place
prompt: Why are the deadline, the fallback, the budgets and the cache key in one settings class?
options:
  - Because pydantic-settings needs every setting in one class
  - So that the hotel reads and changes every limit in one place, without changing code, and every call applies them in the same order
  - Because the async clients need them
answer: So that the hotel reads and changes every limit in one place, without changing code, and every call applies them in the same order
explanation: >-
  Modules 5 and 6 each teach one limit. In production they meet in one call, and a number written in the code is a
  limit nobody can find.
```

```question
id: fallback-price
prompt: The primary may write two replies of 300 tokens with the budget left. The fallback is dearer. What does the fallback get?
options:
  - The same 300 tokens, because the plan was already made
  - Its own plan, from the budget left at its own price, which can be shorter, or no call at all
  - Twice as many, to make up for the failure
answer: Its own plan, from the budget left at its own price, which can be shorter, or no call at all
explanation: >-
  A plan made at one price does not hold at another. Planning again keeps the fallback inside the same budget.
```

```question
id: deadline-fallback
prompt: The primary is overloaded after 7.5 of the guest's 8 seconds. Why is the fallback not called?
options:
  - Because only one provider may be called per message
  - Because what is left of the one deadline, half a second, is below the least time worth starting a call with
  - Because a 529 never falls back
answer: Because what is left of the one deadline, half a second, is below the least time worth starting a call with
explanation: >-
  The deadline is for the whole answer. A fallback that starts with no time left only makes the guest wait longer for
  a person.
```

```question
id: estimate
prompt: In your own words, why does the ledger record the reply's usage rather than the plan?
answer: >-
  Because the plan is an estimate made before the call, from settings, and the provider bills what the reply's usage
  says. The ledger is what the budgets of the next calls are judged against, so it must hold what was really spent.
explanation: >-
  Step 6.3's rule: decide before the call, record after it. Here the input is an estimate too, and the ledger shows
  when the estimate is too low.
```

## Hands-on

`main.py` holds `Limits`, the price list, the async adapters with the look-up round, `Paid`, the clock, the deadline, the ledger, `left_for`, `affordable_tokens`, `planned_cost` and `call_line`. Read `test_main.py` first, then write one function:

- `draft_within(service, guest, day, turn, look_up)`: the primary, then the fallback, each inside the budget at its own price, with its planned cost held while it runs, the time left, one log line and what was really spent.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/85   # this step's folder: 85 is step 8.6
python main.py
ACME_DESK_FALLBACK_PROVIDER=none python main.py   # "none": no fallback
```

The first run answers on the primary, then on the fallback after an overloaded primary, with the ledger and the log. The second hands the overloaded message to a person. On Windows, set the variable with `set` in Command Prompt or `$env:` in PowerShell, as in course 1's step 2.3.

## Recap and next

Every limit in one settings class; each call sized at its own model's price, its plan held in the ledger while it runs, inside one deadline, with one log line; the real cost in the ledger, even for a round that fails half-way. **Next:** step 8.7 replays 104 recorded conversations through the assistant, as the release bar asks.
