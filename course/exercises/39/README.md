# Recap: what we learned

Module 3 lets the model ask the hotel's systems for the facts it does not have, and keeps every decision in code: which tools exist, what their input must look like, whose records may be read, what a result may change, how many rounds a message may take, and which actions wait for a person. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 3.1 · One tool, one round trip

- **The problem.** The model does not know the hotel's breakfast times; they are in the hotel's own system.
- **Our approach.** A tool definition with a name, a description for the model, an input schema from a Pydantic class and `strict`. The model asks with a `tool_use` block; the code checks the name and validates the input before anything runs, then sends the result in a `tool_result` with the same id, in a second request that carries the whole conversation.
- **In production?** Yes. Teams keep each tool's input class beside the function it calls, test the tool's own code like any other, and log each tool call with the request id. Step 5.6 shows that pattern for model calls; logging tool calls and their failures is left to the team, or to the capstone.

### 3.2 · The same tool through the Responses API

- **The problem.** OpenAI's names differ, and the input arrives as a JSON string that nothing has parsed or checked.
- **Our approach.** A function tool with a strict schema, `function_call` items read by `call_id`, the arguments parsed and validated in one step with `model_validate_json`, and `function_call_output` items sent back in the input, because `store` is off.
- **In production?** Yes, and Module 7 puts both shapes behind one interface of our own, so the tool's code is written once.

### 3.3 · Tool input and tool results are untrusted

- **The problem.** The model chooses the tool and its input from a guest's words, and a tool's result can carry words that try to give orders, such as a booking note that asks for a refund.
- **Our approach.** An allow-list instead of calling whatever name the model writes; validated input; a booking read only when it is the signed-in guest's own; every failure given back to the model with `is_error` and fixed words; every result marked as data, with `<` escaped; and every draft checked in plain code for words about money.
- **In production?** Yes. The guest's identity comes from the customer's own sign-in, the allow-list is reviewed like an API, and the hand-over rules grow with the customer's own list of sensitive topics, in code (the capstone's step 8.2 will build them in full).

### 3.4 · A bounded loop

- **The problem.** Some messages need several rounds of tools, a loop has no end of its own, and one tool would change a booking.
- **Our approach.** The loop until `end_turn`, with caps on requests and tool calls counted before anything runs, `tool_choice` `none` on the last request, and a change offered as a request to the front desk: checked, queued as a proposal, and made only when a member of staff approves it.
- **In production?** Yes, with the numbers recorded: teams watch how often a message reaches a cap, and every change a model asks for goes through the same approval screen as a change a person proposes.

## Check questions

```question
id: recap-decides
prompt: Which of these does the model decide in this module?
options:
  - Which tools exist
  - Which tool to ask for, and with what input
  - Whether a change to a booking is made
answer: Which tool to ask for, and with what input
explanation: >-
  The model only asks. The code decides which tools exist (the allow-list), whether the input is valid, whose booking
  may be read, and whether a change is made, which only a person's approval does.
```

```question
id: recap-errors
prompt: What happens when a tool fails in steps 3.3 and 3.4?
options:
  - The exception ends the conversation
  - The model gets a tool_result with is_error and fixed words, and the conversation goes on
  - The tool is run again until it works
answer: The model gets a tool_result with is_error and fixed words, and the conversation goes on
explanation: >-
  The model can tell the guest it cannot help with that, or ask for something else. The exception's own message never
  goes to the model; it belongs in the hotel's own log, by fixed fields such as its class, as step 5.6 shows for model
  calls.
```

```question
id: recap-injection
prompt: In your own words, why is marking a tool result as data not enough on its own?
answer: >-
  Marking helps the model tell data from instructions, but nothing guarantees the model follows it. So what the hotel
  allows is decided in code: only tools on the allow-list can run, changes wait for a person, and every draft is
  checked in plain code before anyone sees it.
explanation: >-
  A rule that depends on the model behaving is a hope. The allow-list, the approval queue and the draft check hold
  whatever the model does.
```

## Further reading

- [Anthropic tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview): tool definitions, `tool_use` and `tool_result`, linked from the SDK's own description of `tools`
- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling): function tools, `function_call` and `function_call_output`, linked from the SDK's own types
- [Anthropic SDK for Python](https://github.com/anthropics/anthropic-sdk-python): `ToolParam`, `ToolUseBlock`, `ToolResultBlockParam` and `tool_choice`
- [OpenAI SDK for Python](https://github.com/openai/openai-python): `FunctionToolParam`, `ResponseFunctionToolCall` and the input items
- [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course): tools and agents through a framework, later on the path

**Next:** Module 4 streams the answer to the front desk's screen as it is written, and deals with a stream that breaks halfway.
