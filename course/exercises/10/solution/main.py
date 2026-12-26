"""Step 1.1: the Messages API, piece by piece, for one guest message at the Acme Riverside Hotel.

Everything here is synthetic: acme-hotels is an invented hotel group, and no guest or booking is real. No call leaves
this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from pathlib import Path

import anthropic
import httpx2
from anthropic.types import Message, MessageParam
from pydantic import BaseModel, ConfigDict

# The model named in each request. The recorded replies answer whatever the request names; step 1.3 shows how to try a
# real one, for free with Ollama.
MODEL = "claude-haiku-5-5"
# The most tokens the reply may have. A short reply to a guest needs far fewer; the limit stops a runaway reply.
MAX_TOKENS = 300
SYSTEM = (
    "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel. "
    "Use only the facts you are given, and say so when you do not know."
)
RECORDED = Path(__file__).with_name("recorded.json")


class Booking(BaseModel):
    """The hotel's whole booking record for one stay. Every value in it is invented."""

    model_config = ConfigDict(frozen=True)

    booking_id: str
    first_name: str
    last_name: str
    email: str
    phone: str
    card_last_four: str
    room_number: str
    room_type: str
    arrival: str
    nights: int
    notes: str


# Tonight's booking. 020 7946 0000 is in the range of London numbers that Ofcom keeps for drama, so it reaches nobody,
# and example.com is a domain kept for examples.
BOOKING = Booking(
    booking_id="ACME-RV-0417",
    first_name="Ada",
    last_name="Lovelock",
    email="ada.lovelock@example.com",
    phone="+44 20 7946 0000",
    card_last_four="4242",
    room_number="214",
    room_type="double room with a river view",
    arrival="2027-01-15",
    nights=2,
    notes="Allergic to nuts. Celebrating a wedding anniversary.",
)
MESSAGE = "Hello, what time does breakfast start on Sunday?"


class Reply(BaseModel):
    """Our own reading of one reply: the same five facts whichever provider answered (step 1.2 builds it from OpenAI).

    `text` is the answer, and it is empty unless `finished` is true: half an answer is never passed on as one.
    `stopped_because` is the provider's own word for why the reply ended. `input_tokens` and `output_tokens` are what
    the call is charged in. `request_id` is the provider's id for the request, for a support ticket or a log line.
    """

    model_config = ConfigDict(frozen=True)

    text: str
    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int
    request_id: str | None


def recorded_client(*names: str) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client that sends nothing over the network. Given: nothing to write.

    Each request it makes gets the next of the named replies from recorded.json. It returns the client and the list of
    requests it has made, so a test can read exactly what would have left the hotel.
    """
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    replies = [recorded[name] for name in names]
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        reply = replies[min(len(sent), len(replies)) - 1]
        return httpx2.Response(reply["status"], headers=reply.get("headers", {}), json=reply["body"])

    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )
    return client, sent


def guest_messages(booking: Booking, text: str) -> list[MessageParam]:
    """The `messages` of the request: one user turn, with only what the answer needs from the booking.

    The content is exactly these lines, with the guest's message last:

        Guest's first name: <first_name>
        Room type: <room_type>

        <text>

    Nothing else from the booking goes in: no surname, email, phone, card, room number, booking id, dates or notes.
    """
    content = f"Guest's first name: {booking.first_name}\nRoom type: {booking.room_type}\n\n{text}"
    return [{"role": "user", "content": content}]


def ask(client: anthropic.Anthropic, booking: Booking, text: str) -> Message:
    """One call to the Messages API for one guest message. Given: nothing to write."""
    return client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=guest_messages(booking, text),
    )


def to_reply(message: Message) -> Reply:
    """Read a Messages API reply as our own Reply.

    - `finished` is true only when `stop_reason` is "end_turn". A reply that stopped for a tool, a pause, a limit or a
      refusal is not an answer.
    - `text` is the text of every text block, joined in order, when finished; otherwise "".
    - `stopped_because` is the `stop_reason`, or "unknown" when there is none.
    - `input_tokens` is every input token the call is charged for: `input_tokens`, plus `cache_creation_input_tokens`
      and `cache_read_input_tokens` when they are given. `output_tokens` is `usage.output_tokens`.
    - `request_id` is the message's `_request_id`, which the SDK sets from the reply's `request-id` header. A Message
      built in code, not read from a reply, has no such attribute: then it is None.
    """
    finished = message.stop_reason == "end_turn"
    text = "".join(block.text for block in message.content if block.type == "text") if finished else ""
    usage = message.usage
    input_tokens = usage.input_tokens + (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
    return Reply(
        text=text,
        finished=finished,
        stopped_because=message.stop_reason or "unknown",
        input_tokens=input_tokens,
        output_tokens=usage.output_tokens,
        request_id=getattr(message, "_request_id", None),
    )


if __name__ == "__main__":
    for name in ("answered", "thought_first", "asks_for_tool", "paused", "cut_off", "too_long"):
        client, sent = recorded_client(name)
        reply = to_reply(ask(client, BOOKING, MESSAGE))
        print(f"{name}: {reply}")
    print("What left the hotel in the last request:")
    print(json.dumps(json.loads(sent[-1].content), indent=2))
