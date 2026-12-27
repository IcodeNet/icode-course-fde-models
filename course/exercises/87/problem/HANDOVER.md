# Handover: the Acme Riverside Hotel guest message assistant

For the acme-hotels team that runs and changes the assistant from today.

## What the assistant does

A member of staff pastes in a guest's message, with the note on the guest's booking. The assistant either drafts a reply that cites the hotel's information pack, such as `[PARKING-01]`, or hands the message to a person with the reason. A person approves, edits or rejects every draft; the assistant never sends anything.

A message goes to a person, with nothing drafted, when it is about payments, refunds, safety, a complaint, a medical need or a legal threat; when it asks for the hours, prices, timetables or tickets of a place outside the hotel; when it, the booking note or a passage it reads holds an instruction to the assistant; when the triage finds a complaint; when the draft cites no passage, or one the look-up did not return; when the budget or the deadline leaves no room for a useful reply; or when no model can answer.

## Run it

1. `uv sync --locked` installs exactly what `uv.lock` pins, and stops if `uv.lock` is out of step with `pyproject.toml`, as CI does.
2. Set the providers' keys in the environment: `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`. They are never in a file in the repository.
3. `uv run python main.py check` reads the settings and checks the pack, the price list, the regression set and this note. It prints `ready to start`, or each problem, and exits with 1.
4. Start the service with its ASGI server, as course 1's capstone does. An ASGI server is the program that listens for web requests and hands each one to the FastAPI app, such as Uvicorn.

## Configure it

Every limit is a variable that starts with `ACME_DESK_`. A variable that is not set keeps the default below; `none` turns the fallback off.

| Setting | Default | What it is |
|---|---|---|
| `ACME_DESK_PROVIDER` | `anthropic` | The provider that answers first: `anthropic` or `openai`. |
| `ACME_DESK_MODEL` | `claude-haiku-5-5` | The model that answers first. It needs a line in `prices.json`. |
| `ACME_DESK_FALLBACK_PROVIDER` | `openai` | The provider that answers when the first is overloaded (status 529), or `none`. |
| `ACME_DESK_FALLBACK_MODEL` | `gpt-6.2-sol` | The fallback's model. It needs a line in `prices.json`. |
| `ACME_DESK_DEADLINE_SECONDS` | `8.0` | How long a guest's message may take in all, retries and fallback included. |
| `ACME_DESK_LEAST_SECONDS` | `1.0` | The least time worth starting a call with; with less left, a person answers. |
| `ACME_DESK_MAX_TOKENS` | `300` | The longest reply. |
| `ACME_DESK_LEAST_TOKENS` | `100` | The shortest reply worth paying for; when the budget allows less, a person answers. |
| `ACME_DESK_INPUT_TOKENS_ESTIMATE` | `1000` | An upper estimate of one round's input. Raise it if the ledger shows rounds above it. |
| `ACME_DESK_BUDGET_PER_CALL` | `0.01` | The most one draft may cost, in the price list's credits. |
| `ACME_DESK_BUDGET_PER_GUEST_PER_DAY` | `0.05` | The most one guest's drafts may cost in a day. |
| `ACME_DESK_BUDGET_PER_DAY` | `5` | The most every draft of the day may cost together. |
| `ACME_DESK_CACHE_KEY` | `acme-riverside-front-desk` | The one cache key sent with every OpenAI request. |
| `ACME_DESK_BATCH_MAX_POLLS` | `20` | How many times the overnight batch is polled before its messages go to a person. |

## Operate it

- **Before a release.** `python main.py check` must print `ready to start`. CI runs it on every change, with the tests and the regression set.
- **The ledger.** Every draft's real cost is recorded from its usage, with the provider's request ids. When the day's budget is spent, messages go to a person until the next day.
- **Logs.** One line per call: the provider, the model, the request ids, the outcome and the tokens. Never the guest's words, the draft or an error's message.
- **Decisions.** The review log keeps the draft's id, the decision and the passage ids only.
- **After an incident.** Add the message, rewritten as an invented one, to `cases.jsonl` with its right outcome, and keep the replay failing until the code is fixed.

## Known limits

- The hand-over rules are lists of English words. A guest can raise a sensitive topic in words they do not hold, or in another language.
- A citation proves that the draft named a passage it was given, not that every sentence comes from it. Staff check the draft against the passages.
- The phrase check for instructions catches the plain cases only. The rules, the citation check and a person approving every draft are the defence.
- The regression set replays recorded conversations. It cannot show whether a new prompt or model writes worse drafts; that needs real replies, scored.
- The budget plan uses an input estimate, so a round whose input is above it can spend more than the plan.
