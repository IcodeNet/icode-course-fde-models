"""Step 1.2: the same guest message through OpenAI's Responses API, read into the same Reply as step 1.1.

Everything here is synthetic: acme-hotels is an invented hotel group, and no guest or booking is real. No call leaves
this computer: `recorded_client` plays the model with the replies saved in recorded.json, through httpx2's
MockTransport, so it needs no network, no API key and no money. Run it with `python main.py`.
"""

import json
from pathlib import Path

import httpx2
import openai
from openai.types.responses import Response
from pydantic import BaseModel, ConfigDict

# The model named in each request, from the OpenAI SDK's own README. The recorded replies answer whatever the request
# names; step 1.3 shows how to try a real one, for free with Ollama.
MODEL = "gpt-6.2-sol"
# The most tokens the reply may have, reasoning tokens included.
MAX_OUTPUT_TOKENS = 300
INSTRUCTIONS = (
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


# The same invented booking as step 1.1. 020 7946 0000 is in Ofcom's range of London numbers kept for drama.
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
    """Our own reading of one reply, the same as step 1.1's: the answer only when finished, why it stopped, the tokens
    the call is charged in, and the provider's request id."""

    model_config = ConfigDict(frozen=True)

    text: str
    finished: bool
    stopped_because: str
    input_tokens: int
    output_tokens: int
    request_id: str | None


def recorded_client(*names: str) -> tuple[openai.OpenAI, list[httpx2.Request]]:
    """An OpenAI client that sends nothing over the network. Given: nothing to write.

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

    client = openai.OpenAI(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )
    return client, sent


def guest_input(booking: Booking, text: str) -> str:
    """The request's input: the same least data as step 1.1's user turn. Given: nothing to write."""
    return f"Guest's first name: {booking.first_name}\nRoom type: {booking.room_type}\n\n{text}"


def ask(client: openai.OpenAI, booking: Booking, text: str) -> Response:
    """One call to the Responses API for one guest message.

    It sends exactly these five fields: `model` (MODEL), `instructions` (INSTRUCTIONS), `input` (guest_input),
    `max_output_tokens` (MAX_OUTPUT_TOKENS) and `store` set to False, because a one-off draft has no reason to be kept
    on the provider's side.
    """
    return client.responses.create(
        model=MODEL,
        instructions=INSTRUCTIONS,
        input=guest_input(booking, text),
        max_output_tokens=MAX_OUTPUT_TOKENS,
        store=False,
    )


def refused(response: Response) -> bool:
    """Whether a message in the output holds a refusal part instead of text. Given: nothing to write."""
    return any(part.type == "refusal" for item in response.output if item.type == "message" for part in item.content)


def to_reply(response: Response) -> Reply:
    """Read a Responses API reply as our own Reply.

    - `finished` is true only when `status` is "completed" and no message in the output holds a refusal.
    - `text` is `output_text` when finished; otherwise "". `output_text` joins the text of the message items only.
    - `stopped_because` is, in this order: "refusal" for a completed reply with a refusal; "incomplete: <reason>" for
      status "incomplete", with the reason from `incomplete_details` ("unknown" when there is none); "failed: <code>"
      for status "failed", with the code from `error` ("unknown" when there is none); otherwise the status, or
      "unknown" when there is none.
    - `input_tokens` is `usage.input_tokens`, which already counts the cached tokens, and `output_tokens` is
      `usage.output_tokens`, which already counts the reasoning tokens. Both are 0 when there is no `usage`.
    - `request_id` is the response's `_request_id`, which the SDK sets from the reply's `x-request-id` header, or None
      when the Response was not read from a reply.
    """
    refusal = response.status == "completed" and refused(response)
    finished = response.status == "completed" and not refusal
    text = response.output_text if finished else ""
    if refusal:
        stopped_because = "refusal"
    elif response.status == "incomplete":
        details = response.incomplete_details
        stopped_because = f"incomplete: {details.reason if details and details.reason else 'unknown'}"
    elif response.status == "failed":
        stopped_because = f"failed: {response.error.code if response.error else 'unknown'}"
    else:
        stopped_because = response.status or "unknown"
    usage = response.usage
    return Reply(
        text=text,
        finished=finished,
        stopped_because=stopped_because,
        input_tokens=usage.input_tokens if usage else 0,
        output_tokens=usage.output_tokens if usage else 0,
        request_id=getattr(response, "_request_id", None),
    )


if __name__ == "__main__":
    for name in ("answered", "thought_first", "cut_off", "refused", "failed", "cached"):
        client, sent = recorded_client(name)
        print(f"{name}: {to_reply(ask(client, BOOKING, MESSAGE))}")
    print("What left the hotel in the last request:")
    print(json.dumps(json.loads(sent[-1].content), indent=2))
