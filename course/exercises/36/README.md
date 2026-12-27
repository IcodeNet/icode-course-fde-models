# A bounded loop

## Concept

Steps 3.1 to 3.3 answer one round of tool calls and send a second round to a person. Many messages need more. "Could I stay one more night on booking ACME-RV-0417?" takes a look at the booking, then a request to add the night, then an answer: three requests. The model decides how many rounds it wants, and a loop that answers every round for as long as the model asks has no end of its own. Each round is a request that costs money, and time while the guest waits.

The message also asks for something new: a **change**. Every tool so far only reads. Adding a night changes a booking, the hotel's bill and a room's availability, and a model's request for it comes from text a guest wrote. This step runs the loop until the model answers, inside limits on requests and tool calls, and offers the change as a request to the front desk: the model can ask for it, and only a member of staff can make it.

## Theory

**The loop.** Each request sends the whole conversation, as in step 3.1: the guest's turn, then for each round the reply sent back with `to_param()` and a user turn with the results of its tool calls. The loop ends when the model answers (`stop_reason` `end_turn`), and that draft goes through step 3.3's `check_draft`, as every draft does; a reply with no text, or only spaces, goes to a person. The given `run_read` handles a failed look-up as step 3.3 does: an `is_error` result with fixed words, never an exception. Any other stop goes to a person, as in step 1.1.

**Two caps, decided in code.** `MAX_REQUESTS` is 4 and `MAX_TOOL_CALLS` is 6, settings the hotel chooses for one guest message: a look-up, a request and an answer need three requests, and one more leaves room without letting a conversation run on. When either is reached, the message goes to a person:

- **Requests.** The loop makes at most `MAX_REQUESTS`. The recorded client refuses a fifth, so a loop without a cap fails the tests instead of running for ever.
- **Tool calls, counted before they run.** One reply can hold several `tool_use` blocks (step 3.1). The count covers every block across the conversation, and it is checked before any of a reply's tools run, so a reply that asks for seven look-ups runs none of them.

Module 5 adds a deadline in time across the whole answer; these caps count requests and calls.

**`tool_choice`: who decides whether a tool is used.** The request's `tool_choice` takes four forms in anthropic 2.25.0, each described in the SDK's own types:

| `tool_choice` | The SDK's description |
|---|---|
| `{"type": "auto"}` | "The model will automatically decide whether to use tools." |
| `{"type": "any"}` | "The model will use any available tools." |
| `{"type": "tool", "name": ...}` | "The model will use the specified tool with `tool_choice.name`." |
| `{"type": "none"}` | "The model will not be allowed to use tools." |

Every request but the last sends `auto`. The last sends `none`, so the model is asked for an answer from what it already has, not for one more tool. A reply that still asks for a tool on the last request, as an endpoint that does not enforce `tool_choice` could send, ends the loop at once: none of its tools run, nothing is queued, and the message goes to a person. `auto`, `any` and `tool` also take `disable_parallel_tool_use`, for at most one tool call per reply.

**A change waits for a person.** `add_night` is offered to the model with a description that says what happens: "Ask the front desk to add one night ... A member of staff decides." When the model asks for it, `handle` checks the input and that the booking is the guest's own, exactly as for a read, then adds a `Proposal` to the staff's queue and gives the model a plain result: "A member of staff will review this request and reply to the guest. Nothing has changed yet." It is not an error: the request was taken, and the model can tell the guest so. The hotel's system is never changed in the loop. A member of staff reads the proposal and, if they agree, `approve` makes the change.

Three things this rule does not allow, whatever the conversation says:

- **The guest saying yes.** "Yes, add it" in the chat is text, like any message; it can be typed by anyone holding the guest's phone, or copied in from elsewhere. The hotel's rule is that a person at the desk decides.
- **The model saying it is done.** The draft says the request was passed on, because that is what happened. A draft that says otherwise is still only a draft: nothing is sent to the guest automatically, and in the capstone a person will approve, edit or reject every draft (step 8.5).
- **A proposal for another guest's booking.** It is refused before it reaches the queue, as a read of it is in step 3.3.

**Where this stops.** One bounded loop, with read tools and one queued change, is as far as this module goes. Agents that plan over many tools, and MCP servers that offer a customer's systems as tools, are the work of [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) and [course 3, MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents); both keep these two rules: caps in code, and changes approved by a person.

## Check questions

```question
id: why-caps
prompt: Why does the loop need a cap on requests, even when every tool is safe to run?
options:
  - Because the SDK refuses more than four requests
  - Because the model decides how many rounds it asks for, and each round is a request that costs money and time
  - Because the conversation cannot hold more than four turns
answer: Because the model decides how many rounds it asks for, and each round is a request that costs money and time
explanation: >-
  A loop that answers every request for a tool ends only when the model stops asking. The cap is the hotel's decision,
  in code; when it is reached, a person reads the message.
```

```question
id: count-before-run
prompt: A reply asks for seven look-ups, and MAX_TOOL_CALLS is 6. How many of them run?
options:
  - Six, the first six in order
  - None of them
  - All seven, and the loop stops afterwards
answer: None of them
explanation: >-
  The calls are counted before any of a reply's tools run. Running some and then stopping would read the hotel's
  systems for a conversation that is already going to a person.
```

```question
id: tool-choice-none
prompt: What does the last request send as tool_choice, and why?
options:
  - '{"type": "any"}, so the model uses a tool one last time'
  - '{"type": "none"}, so the model is asked for an answer instead of another tool'
  - Nothing, because tool_choice can only be sent once
answer: '{"type": "none"}, so the model is asked for an answer instead of another tool'
explanation: >-
  The SDK describes none as not allowing the model to use tools. On the last request, a request for another tool
  could not be answered anyway, so the model is asked to answer from what it has.
```

```question
id: change-queued
prompt: The model asks for add_night on the guest's own booking. What does handle do?
options:
  - Adds the night, because the booking is the guest's own
  - Queues a Proposal for a member of staff and tells the model that nothing has changed yet
  - Returns an error, because changes are not allowed
answer: Queues a Proposal for a member of staff and tells the model that nothing has changed yet
explanation: >-
  The request is taken, so it is not an error, and the model can tell the guest it was passed on. Only a person's
  approval changes the booking.
```

```question
id: guest-yes
prompt: In your own words, why is the guest typing "yes, please add the night" not enough to make the change?
answer: >-
  Because a message in the chat is text, like any other input: anyone with the phone could type it, or it could be
  copied in, and the model reads it as words, not as proof. The hotel's rule is that a member of staff decides changes,
  so the change waits in the queue for a person.
explanation: >-
  Approval has to come from someone the hotel trusts to make the change, through the hotel's own screen, not from a
  sentence in the conversation.
```

## Hands-on

`main.py` holds the tools' classes, `Guest`, `Hotel` (which keeps every look-up and every night added), `READS` and `CHANGES`, `Proposal`, `ForAPerson`, `recorded_client` (which refuses a request after the last recorded reply), `failed`, `run_read` and `check_draft` from step 3.3, `ask` (which sends a `tool_choice`) and `approve`, the staff's side. Read `test_main.py` first, then write two functions:

- `handle(block, guest, hotel, queue)`, a change checked and queued, never made, and a read passed to `run_read`;
- `converse(client, text, guest, hotel, queue)`, the loop with its two caps and `tool_choice` `none` on the last request.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/36   # this step's folder: 36 is step 3.4
python main.py
```

It answers the request for one more night in three requests, shows the proposal waiting for a person, and then approves it the way a member of staff would.

## Recap and next

The loop runs until the model answers, inside two caps that the code sets and counts before anything runs, with `tool_choice` `none` on the last request. A tool that changes something only queues a proposal, and only a person's approval makes the change. **Next:** the recap goes back over Module 3, and Module 4 streams the answer to the screen as it is written.
