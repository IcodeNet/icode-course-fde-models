"""Step 1.4: one conversation with a guest, kept by us (Messages API) or by the provider (Responses API).

Everything here is synthetic: acme-hotels is an invented hotel group, and no guest is real. No call leaves this
computer: the clients play the model with the replies saved in recorded.json, through httpx2's MockTransport, so it
needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from pathlib import Path

import anthropic
import httpx2
import openai
from anthropic.types import Message, MessageParam
from openai import omit
from openai.types.responses import Response
from pydantic import BaseModel, ConfigDict

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
MAX_TOKENS = 300
INSTRUCTIONS = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")
# Tonight's conversation with one guest, a turn at a time.
TURNS = [
    "What time does breakfast start on Sunday?",
    "And on Monday?",
    "Thank you. Is parking free?",
]


class Reply(BaseModel):
    """Our own reading of one reply, as in steps 1.1 and 1.2."""

    model_config = ConfigDict(frozen=True)

    text: str
    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int
    request_id: str | None


def anthropic_reply(message: Message) -> Reply:
    """Step 1.1's to_reply. Given: nothing to write."""
    finished = message.stop_reason == "end_turn"
    usage = message.usage
    return Reply(
        text="".join(block.text for block in message.content if block.type == "text") if finished else "",
        finished=finished,
        stopped_because=message.stop_reason or "unknown",
        input_tokens=usage.input_tokens
        + (usage.cache_creation_input_tokens or 0)
        + (usage.cache_read_input_tokens or 0),
        output_tokens=usage.output_tokens,
        request_id=getattr(message, "_request_id", None),
    )


def openai_reply(response: Response) -> Reply:
    """Step 1.2's to_reply, shortened: this step's recordings hold no refusals. Given: nothing to write."""
    finished = response.status == "completed"
    usage = response.usage
    return Reply(
        text=response.output_text if finished else "",
        finished=finished,
        stopped_because=response.status or "unknown",
        input_tokens=usage.input_tokens if usage else 0,
        output_tokens=usage.output_tokens if usage else 0,
        request_id=getattr(response, "_request_id", None),
    )


def recorded_transport(*names: str) -> tuple[httpx2.Client, list[httpx2.Request]]:
    """An httpx2 client that answers each request with the next named reply. Given: nothing to write."""
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    return httpx2.Client(transport=httpx2.MockTransport(answer)), sent


def recorded_anthropic(turns: int = len(TURNS)) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that replays the Messages API turns. Given: nothing to write."""
    http_client, sent = recorded_transport(*(f"messages_turn_{n}" for n in range(1, turns + 1)))
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def recorded_openai(turns: int = len(TURNS)) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client that replays the Responses API turns. Given: nothing to write."""
    http_client, sent = recorded_transport(*(f"responses_turn_{n}" for n in range(1, turns + 1)))
    return openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


class MessagesConversation:
    """A conversation whose history we keep and send whole, every turn: the Messages API keeps nothing between calls."""

    def __init__(self, client: anthropic.Anthropic) -> None:
        self.client = client
        self.history: list[MessageParam] = []

    def say(self, text: str) -> Reply:
        """Send the guest's next turn, with the whole conversation before it, and keep the model's reply.

        - Call `messages.create` with ANTHROPIC_MODEL, MAX_TOKENS, `system` set to INSTRUCTIONS, and `messages` set to
          every earlier turn and reply in `history`, once, then this turn, {"role": "user", "content": text}, once.
        - Only when the call returns, add this turn and then the model's reply to `history`, the reply with
          `message.to_param()`, the SDK's own way to send a reply back. A call that raises leaves `history` as it was,
          so a retried turn is not sent twice.
        - Return the reply read by `anthropic_reply`.
        """
        turn: MessageParam = {"role": "user", "content": text}
        message = self.client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=MAX_TOKENS,
            system=INSTRUCTIONS,
            messages=[*self.history, turn],
        )
        self.history += [turn, message.to_param()]
        return anthropic_reply(message)


class ResponsesConversation:
    """A conversation that the provider keeps: each turn names the response before it with `previous_response_id`."""

    def __init__(self, client: openai.OpenAI) -> None:
        self.client = client
        self.previous_id: str | None = None

    def say(self, text: str) -> Reply:
        """Send the guest's next turn only, and name the previous response so the provider adds the history.

        - Call `responses.create` with OPENAI_MODEL, `max_output_tokens` set to MAX_TOKENS, and `input` set to this
          turn's text alone.
        - Send `instructions` (INSTRUCTIONS) on every turn: the SDK's description of `instructions` says that the
          instructions of a previous response are not carried over.
        - Send `store=True`: the next turn continues from this response, so it is kept.
        - Send `previous_response_id` from the second turn on, set to the id of the last response; on the first turn,
          leave it out (pass `omit`, not None, which would send null).
        - Keep this response's id for the next turn, and return the reply read by `openai_reply`.
        """
        response = self.client.responses.create(
            model=OPENAI_MODEL,
            instructions=INSTRUCTIONS,
            input=text,
            max_output_tokens=MAX_TOKENS,
            store=True,
            previous_response_id=self.previous_id if self.previous_id is not None else omit,
        )
        self.previous_id = response.id
        return openai_reply(response)


if __name__ == "__main__":
    anthropic_client, anthropic_sent = recorded_anthropic()
    openai_client, openai_sent = recorded_openai()
    ours, theirs = MessagesConversation(anthropic_client), ResponsesConversation(openai_client)
    for turn in TURNS:
        mine, kept = ours.say(turn), theirs.say(turn)
        print(f"Guest: {turn}")
        print(f"  Messages API:  {mine.text}  ({mine.input_tokens} input tokens)")
        print(f"  Responses API: {kept.text}  ({kept.input_tokens} input tokens)")
    print(f"Bytes we sent on the last turn: {len(anthropic_sent[-1].content)} with the whole history, ", end="")
    print(f"{len(openai_sent[-1].content)} with previous_response_id.")
