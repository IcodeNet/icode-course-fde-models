# One tool, one round trip

## Concept

Module 2 makes the model's answer keep to a shape, and checks it against the hotel's own facts. The answer itself still comes only from what the model already has. A guest asks when breakfast starts on Sunday, and the model does not know: the times are in the hotel's own system. In step 1.1, one recorded reply says exactly that, and passes the guest to the front desk.

**Tool use**, also called function calling, closes that gap without handing the model the hotel's systems. The request describes a tool: a name, what it does, and the shape of its input. The model cannot run it. It can only ask, by stopping with `stop_reason` `tool_use` and a `tool_use` block that names the tool and gives its input. Your code then decides whether to run it, runs it, and sends the result back in a second request, and the model writes its answer from the result. The model asks; your code decides. This step makes one round trip with one tool, through Anthropic's Messages API. [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) teaches tools through a framework later on the path; here every request and every decision is in your own code.

## Theory

**The tool definition.** `tools` in the request is a list of definitions (`ToolParam` in anthropic 2.25.0):

| Field | What it holds | Here |
|---|---|---|
| `name` | how the model names the tool in a `tool_use` block | `breakfast_times` |
| `description` | what the tool does, written for the model; the SDK's own note says to make it as detailed as possible | "The Acme Riverside Hotel's breakfast times for one day of the week." |
| `input_schema` | a JSON schema for the input the model writes | `BreakfastQuery.model_json_schema()`, written by Module 2's rules |
| `strict` | in the SDK's words, "When true, guarantees schema validation on tool names and inputs" | `True` |

`BreakfastQuery` has one field, `day`, one of the seven days in lower case, with extra fields forbidden and nothing converted on the way in. `strict` asks the provider to hold the input to the schema; as in Module 2, your code checks it again, because a request can reach an endpoint that does not enforce it, and the tool is your code, run on your data.

**What comes back.** A reply that asks for a tool stops with `stop_reason` `tool_use` (step 1.1). Its `content` can hold text first ("Let me check Sunday's breakfast times."), which is not the answer, and then one or more `tool_use` blocks (`ToolUseBlock`):

| Field | What it holds |
|---|---|
| `id` | the provider's id for this one request for a tool: `toolu_acme_…` in the recordings |
| `name` | the tool the model asks for |
| `input` | the input, already read from JSON into a dictionary |

**The round trip.** The SDK's own description of `tools` gives the pattern: run the tool with the input the model wrote, then "return the following back to the model in a subsequent `user` message": a `tool_result` block with the same `tool_use_id`, and the result as its `content`. The second request sends the whole conversation, as step 1.4 does, because the model keeps nothing between calls:

```text
user        Hello, what time does breakfast start on Sunday?
assistant   "Let me check Sunday's breakfast times."  +  tool_use  id=toolu_acme_recorded_01_1  {"day": "sunday"}
user        tool_result  tool_use_id=toolu_acme_recorded_01_1  "Breakfast on Sunday is served from 7:30 to 11:00 ..."
```

The assistant turn is the first reply sent back as it came, with `to_param()` (step 1.4): it holds the `tool_use` block that the result answers. The `tool_use_id` is how a result is matched to the request for it. A result with another id answers nothing the model asked. When one reply holds two `tool_use` blocks, for Saturday and Sunday, the code answers each one, in order, in one user turn. `tool_choice` with `disable_parallel_tool_use` limits a reply to at most one `tool_use` block (the SDK's `ToolChoiceAutoParam`); step 3.4 uses `tool_choice`.

**The model asks; your code decides.** Two checks come before anything runs:

- **Only the tool the model was given.** A `tool_use` block for any other name runs nothing. This step has one tool, so the check is one comparison; step 3.3 turns it into an allow-list.
- **Only input that validates.** `BreakfastQuery.model_validate(block.input)` runs before the tool. `"Sunday morning"`, a missing day, a day as a number and an extra field are all refused, and the tool never sees them.

In this step either failure sends the message to a person. Step 3.3 gives the error back to the model instead, so the conversation can go on.

**A draft needs text.** A reply that ends with `end_turn` and holds no text, or only spaces, in either request, is not a draft: it goes to a person as "the reply holds no draft".

**One round trip only.** If the second reply asks for another tool, this step does not answer it: the message goes to a person. A loop that keeps answering needs limits, and step 3.4 builds it. Each round trip is one more request, and the tool definitions go with every request, so they are part of what every request carries.

## Check questions

```question
id: model-cannot-run
prompt: What does the model do with the breakfast_times tool?
options:
  - It runs the tool on the provider's side and reads the times
  - It asks for the tool with a tool_use block, and the hotel's code decides whether to run it
  - It reads the hotel's system directly through the input schema
answer: It asks for the tool with a tool_use block, and the hotel's code decides whether to run it
explanation: >-
  A client tool is your own code. The model can only stop with stop_reason tool_use and a block that names the tool and
  gives its input. Running it, and whether to run it at all, is your code's decision.
```

```question
id: same-id
prompt: Which id does the tool_result block carry?
options:
  - The id of the message that asked for the tool
  - The id of the tool_use block it answers
  - A new id that the hotel's code makes up
answer: The id of the tool_use block it answers
explanation: >-
  tool_use_id matches the result to the request for it. A reply can ask for two tools at once, and each result says
  which request it answers.
```

```question
id: validate-first
prompt: The tool definition sets strict to True. Why does run_tool still validate the input before it runs the tool?
options:
  - Because strict has no effect on tools
  - Because the input comes from outside the hotel's code, and an endpoint that does not enforce the schema can send anything
  - Because Pydantic needs a model to call the tool
answer: Because the input comes from outside the hotel's code, and an endpoint that does not enforce the schema can send anything
explanation: >-
  The tool is the hotel's own code, run on its own data. Module 2's rule holds: the schema is what we ask for, and the
  class is the check on our side.
```

```question
id: second-request
prompt: What does the second request send?
options:
  - Only the tool_result block
  - The guest's turn, the first reply sent back as it came, and a user turn with the tool_result blocks
  - The guest's turn and the tool's result as plain text in the system prompt
answer: The guest's turn, the first reply sent back as it came, and a user turn with the tool_result blocks
explanation: >-
  The model keeps nothing between calls, so the request carries the whole conversation, as in step 1.4. The assistant
  turn holds the tool_use block that the result answers.
```

```question
id: why-not-loop
prompt: In your own words, why does this step send a second request for a tool to a person instead of answering it?
answer: >-
  Because answering every request for a tool is a loop, and a loop needs limits on turns and tool calls, and a rule for
  actions that change something. One round trip has none of those risks; step 3.4 builds the loop with its limits.
explanation: >-
  Each round trip is a request that costs money and time while the guest waits. Stopping after one is the simplest
  safe limit until the loop has its own.
```

## Hands-on

`main.py` holds the settings, `BreakfastQuery`, `Hotel` (the hotel's system, which keeps every query it runs), `ForAPerson`, `recorded_client`, `ask` and `text_of`. Read `test_main.py` first, then write three functions:

- `breakfast_tool()`, the tool definition, with `BreakfastQuery`'s schema as its input schema;
- `run_tool(block, hotel)`, the name and the input checked, the tool run, and a `tool_result` with the block's own id;
- `answer(client, text, hotel)`, one request, then one round trip when the model asks for the tool.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/30   # this step's folder: 30 is step 3.1
python main.py
```

It answers one guest message with one round trip to the tool, and prints what the second request sent back.

## Recap and next

The model asks for a tool; the code checks the name and the input, runs it, and sends the result back with the same id, in a second request that carries the whole conversation. **Next:** step 3.2 makes the same round trip through OpenAI's Responses API, where the input arrives as a JSON string.
