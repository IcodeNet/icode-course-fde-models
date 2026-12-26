# Conversation state: who keeps the history

## Concept

Steps 1.1 to 1.3 send one message and read one reply. A guest rarely stops at one. "What time does breakfast start on Sunday?" is followed by "And on Monday?", which means nothing on its own: the model needs the turn before it. A model keeps nothing between calls, so someone has to keep the conversation and give it back every turn. With the Messages API, that is our code. With the Responses API, it can be the provider, if we let it keep each response. Each choice changes what we send, what the call costs and what the provider stores for later retrieval, and those are the decisions this step makes visible. Either way, every request reaches the provider, and its retention terms apply to what it receives, as step 1.1 explains.

## Theory

**We keep it: the Messages API.** The request's `messages` is the whole conversation, turns of `user` and `assistant` in order. The SDK's description of `messages` says that the model works on alternating turns, that each request gives the earlier turns, and that two turns in a row with the same role are combined. So each turn:

1. add the guest's turn to the history;
2. send the whole history, once;
3. add the model's reply to the history with `message.to_param()`, the SDK's own way to turn a `Message` into a turn you can send back (it keeps every block, which Module 3 needs for tools).

Two mistakes break it quietly. Sending the new turn twice (once in the history, once more on the end) gives the model two user turns in a row, which the API combines into one: the guest seems to repeat themselves. Dropping a reply gives the model the guest's questions without its own answers. Neither raises an error; the tests read the exact `messages` of every request. A third is easy to miss: a call that fails (an overloaded service, say) must leave the history as it was, or a retry of the same turn sends it twice; so `say` adds the turn and the reply only once the call returns.

**The provider keeps it: the Responses API.** Each turn sends only its own `input`, and names the response before it with `previous_response_id`, which the SDK's description of the create parameter calls the unique ID of the previous response, used to create multi-turn conversations; it points to OpenAI's [conversation state guide](https://developers.openai.com/api/docs/guides/conversation-state). The provider adds the earlier turns from the stored response. Three rules come from the SDK's own descriptions:

- **Instructions are not carried over.** The description of `instructions` says that with `previous_response_id`, the instructions of a previous response are not carried over to the next one. Send them every turn.
- **The response must be kept.** `store` decides whether the response is kept for later retrieval; it defaults to true, and a stored response is kept for at least 30 days. A conversation continues from stored responses, so this step sends `store=True` on purpose rather than leaving it to the default. Step 1.2's one-off draft sends `store=False`.
- **Leave the field out on the first turn.** `previous_response_id=None` sends `null`; `omit`, from the SDK, leaves the field out (`tests/test_sdks.py` shows both). The first turn has no previous response.

The `Response` type also has `conversation`, for a conversation object that OpenAI keeps; its description says it cannot be used together with `previous_response_id`. This step uses `previous_response_id` only.

**What each one costs and keeps.**

| | We keep it (Messages API) | The provider keeps it (Responses API) |
|---|---|---|
| What each turn sends | the whole history, so the request grows every turn | this turn only, and the id of the last response |
| What the model reads | the whole conversation, every turn | the whole conversation, every turn |
| Input tokens | grow every turn: the earlier turns are part of the request, and `usage.input_tokens` counts its input | the earlier turns are part of what the model reads; how they are counted and charged is in OpenAI's conversation state guide and pricing page (Module 6 checks it) |
| Stored for later retrieval | no such feature: the next call brings everything again. The provider still receives the whole history on every call, and its retention terms and your organisation's settings apply to it | every stored response, for at least 30 days |
| Whose copy the conversation continues from | the hotel's own, in our code: we decide what to drop or shorten | the provider's stored responses, under their ids |

The token counts in this step's recordings (60, 95, 131 and 58, 92, 127) are illustrative, written by hand to show the pattern, not measured from a real model. The model reads the whole conversation on every turn in both. `previous_response_id` saves us sending it; it does not make the model read less. How OpenAI charges for the earlier turns of a stored conversation is on its pricing and conversation-state pages, and Module 6 prices tokens. For the hotel, the last two rows matter most: guest messages stored on the provider's side for later retrieval, for weeks, is a decision for the hotel, not a default to inherit. Keeping the history ourselves means the hotel owns the copy the conversation continues from; it does not mean the provider never sees it.

The Anthropic SDK has a similar choice in its `beta` part: anthropic 2.25.0's `client.beta.messages.create` takes a `thread` argument that asks the server to hold the conversation, while `client.messages.create` has no such argument (`tests/test_sdks.py` checks both). This course uses the API outside `beta`, so Anthropic conversations here are kept by our code.

## Check questions

```question
id: who-keeps
prompt: With the Messages API, where is the guest's conversation kept between turns?
options:
  - On Anthropic's side, under the message id
  - In our code, which sends the whole history with every request
  - 'Nowhere: each turn starts again'
answer: In our code, which sends the whole history with every request
explanation: >-
  client.messages.create stores nothing for the next call to continue from. The code keeps the turns and replies, and sends them all,
  once each and in order, every time.
```

```question
id: instructions-again
prompt: The second turn sends previous_response_id and no instructions. What does the model get?
options:
  - The first turn's instructions, because the history is kept
  - No instructions, because instructions are not carried over from a previous response
  - An error, because instructions are required
answer: No instructions, because instructions are not carried over from a previous response
explanation: >-
  The SDK's description of instructions says so: with previous_response_id, the earlier instructions are not carried
  over. The draft would then lose the hotel's rules from the second turn on, without any error.
```

```question
id: tokens-either-way
prompt: The Responses API conversation sends only the new turn. Does the model read fewer input tokens than with the whole history?
options:
  - Yes, it reads only the new turn
  - No, the model reads the whole conversation either way; we only send less
answer: No, the model reads the whole conversation either way; we only send less
explanation: >-
  The provider adds the earlier turns from the stored response before the model reads them, so they are in the
  model's input either way. This step's token numbers are illustrative; OpenAI's conversation state guide says how the
  earlier turns are counted. What changes is who carries the history, and who keeps it.
```

```question
id: kept-for-weeks
prompt: In your own words, what does the hotel accept when it uses previous_response_id for guest conversations?
answer: >-
  That every turn of the conversation is stored on OpenAI's side, for at least 30 days by default, so the guest's
  messages stay retrievable on the provider's side after the conversation ends. In exchange, the code sends less and keeps no history.
explanation: >-
  Keeping the history ourselves means it stays in the hotel's systems, where the hotel decides how long it lives and
  what is shortened or removed. Neither is wrong; it is a decision to make and write down.
```

## Hands-on

`main.py` holds `Reply`, `anthropic_reply` and `openai_reply` (the readers of steps 1.1 and 1.2), the recorded clients and the guest's three turns. Write two methods, and read `test_main.py` first:

- `MessagesConversation.say(text)` adds the turn, sends the whole history, adds the reply with `to_param()`, and returns the `Reply`.
- `ResponsesConversation.say(text)` sends this turn with the instructions, `store=True` and, from the second turn, the previous response's id, then keeps the new id.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/16   # this step's folder: 16 is step 1.4
python main.py
```

It holds the conversation both ways, prints each answer with its input tokens, and compares the size of the last request.

## Recap and next

You hold a conversation both ways, send the instructions every turn, and know that the model reads the whole conversation either way, while only one way stores it on the provider's side for later retrieval, and both send it to the provider. **Next:** the recap of Module 1.
