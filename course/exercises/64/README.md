# Budgets per call, per guest and per day

## Concept

Step 6.2 says what every reply cost, after it arrived. A ledger that only adds up cannot stop anything: a guest who sends forty long messages, or a bug that calls the model in a loop, is on the bill before anyone reads it. This step sets **budgets**, the most that one call, one guest in a day and the whole hotel in a day may spend, and checks them **before** each call, so that the call is shortened, moved to a cheaper model, or not made at all.

## Theory

**Three limits, the tightest wins.** `Budgets` holds three settings, in the invented credits of step 6.2: `per_call`, `per_guest_per_day` and `per_day`. `left_for` reads what has been spent (`Spend`, the ledger cut down to who, which day and how much) and takes the least of: one call's budget, what is left of this guest's budget today, and what is left of the hotel's today. It also names which limit that is, because "this guest has used their budget" and "the hotel has used today's" are different messages for the front desk.

**`max_tokens` from the money left.** Before a request is sent, step 6.1's count says about how many input tokens it holds; the output is not known, but it cannot be longer than `max_tokens` (step 1.1). So an **estimate** of the most a call can cost is its counted input at the higher of the fresh input price and the cache-write price (input written to the cache can cost more than input read fresh, as in the invented prices, 7.5 against 6), plus `max_tokens` at the output price. `affordable_tokens` turns that round: pay for the input first, then as many whole output tokens as the rest pays for, rounded down, and that number is sent as `max_tokens`. It is an estimated cap, not a guarantee: what is billed is the reply's own `usage`, which step 6.2 prices, and it can differ a little from the count made before the call. A team keeps a margin below each budget for that, and the next plan always uses the real spend. Input read fresh or from the cache (step 6.4) costs less than the estimate assumes.

**A shorter reply can be cut off.** A reply that reaches `max_tokens` stops there, with `stop_reason` `max_tokens` (step 2.3 reads it). It is paid for, but it is not a whole answer, so `draft_within` records its cost and returns `CutShort` with what it says so far, for a person to finish; it never passes it off as a complete draft. Any other ending, such as a refusal or a request for a tool, is not a draft at all, and returns `NoDraft` with the reason (step 1.1's rule); only `end_turn` gives a draft. Every reply is priced by the model it names (`reply.model`), as step 6.2 does, not by the one the plan asked for.

**Shorten, switch, refuse.** `plan_call` tries, in order:

| Budget left | Plan |
|---|---|
| enough for the better model's full reply | `Call(PRIMARY, MAX_TOKENS)` |
| enough for at least `LEAST_TOKENS` from the better model | `Call(PRIMARY, <fewer tokens>)`: a shorter reply |
| enough for at least `LEAST_TOKENS` from the cheaper model | `Call(CHEAPER, ...)`: the cheaper model |
| less | `Refused(<which budget>)`: the message goes to a person |

`LEAST_TOKENS` (100) is the shortest reply worth writing; a reply cut below it would end before it says anything useful. Which models, and the order, are settings, like step 5.5's fallback; a team that would rather refuse than switch models takes the cheaper one out.

**Before the call, then after it.** `draft_within` plans first. A refused plan sends nothing, so it costs nothing. An allowed one is sent with the plan's model and `max_tokens`, and then its real cost, from its own `usage`, goes into `spent`. Checking the budget after the call is the mistake to avoid: by then the money is spent. The real cost is usually less than the plan's worst case, and the next call's budget uses the real one.

**Shared in production.** Here `spent` is a list in memory. A service with several workers keeps it where they all see it, such as the service's database (course 1's Module 6 puts a service on one), and adds each call's cost in the same transaction that checks the budget, or two workers can each spend the last of it. The capstone (step 8.6) keeps the ledger per day.

## Check questions

```question
id: before-not-after
prompt: Why does draft_within check the budget before the call and not after it?
options:
  - Because the SDK refuses a call over budget
  - Because after the call the money is already spent; checking before can shorten, switch or refuse the call
  - Because usage is only known before the call
answer: Because after the call the money is already spent; checking before can shorten, switch or refuse the call
explanation: >-
  The ledger records what happened. A budget is a decision, so it is made while there is still something to decide.
```

```question
id: max-tokens-from-budget
prompt: 0.005 credits are left. Sonnet costs 6 credits per million input tokens, 7.5 per million written to the cache and 30 per million output tokens, and the request has 100 input tokens. What max_tokens does affordable_tokens give?
options:
  - "166"
  - "141"
  - "300"
answer: "141"
explanation: >-
  The input is budgeted at the higher input price, 0.00075, leaving 0.00425, which pays for 141.67 output tokens at
  0.00003 each, rounded down.
```

```question
id: which-limit
prompt: The guest has spent nothing today, but the hotel has 0.005 credits left of its day. Which limit does left_for name?
options:
  - call
  - guest
  - day
answer: day
explanation: >-
  The least of the three wins, and naming it tells the front desk whether this guest or the whole hotel has reached
  a limit.
```

```question
id: least-tokens
prompt: Why does plan_call refuse rather than send a call with max_tokens of 30?
options:
  - Because the SDK refuses max_tokens under 100
  - Because a reply cut at 30 tokens ends before it says anything useful, so it costs money and still needs a person
  - Because 30 is an odd number
answer: Because a reply cut at 30 tokens ends before it says anything useful, so it costs money and still needs a person
explanation: >-
  LEAST_TOKENS is the hotel's shortest useful reply, a setting. Below it, a person answers without the cost.
```

## Hands-on

`main.py` holds the settings, `Price`, `Prices`, `Budgets`, `Spend`, `Call`, `CutShort`, `NoDraft`, `Refused`, `REASONS`, `load_prices`, `recorded_client` and `spend_of`, which prices a reply as step 6.2 does. Read `test_main.py` first, then write four functions:

- `left_for(spent, guest, day, budgets)`, the tightest limit and its name;
- `affordable_tokens(left, input_tokens, price)`, the output tokens that the money left pays for;
- `plan_call(spent, guest, day, input_tokens, budgets, prices)`, shorten, switch or refuse;
- `draft_within(client, spent, guest, day, text, input_tokens, budgets, prices)`, plan, call, record, and say when a reply was cut off.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/64   # this step's folder: 64 is step 6.3
python main.py
```

It plans a call for a guest with nothing spent and for one with little left, then drafts a reply and adds its cost.

## Recap and next

Three budgets, the tightest one named; `max_tokens` from the money left; shorten, then switch, then refuse; decided before the call and recorded after it. **Next:** step 6.4 pays less for the hotel's long instructions, which every call sends again, with prompt caching.
