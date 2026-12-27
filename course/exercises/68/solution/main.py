"""Step 6.5: the overnight re-triage of the day's messages, sent as one batch, polled, and read back by custom id.

Everything here is synthetic: acme-hotels is an invented hotel group, and no message comes from a real guest. No call
leaves this computer: the recorded clients play both providers' batch APIs with the replies saved in recorded.json,
through httpx2's MockTransport, so they need no network, no API key and no money. Run it with `python main.py`.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import openai
from anthropic.types.messages import MessageBatch, MessageBatchIndividualResponse
from pydantic import ValidationError

ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
MAX_TOKENS = 300
# How often to ask whether the batch has ended, and how many times before giving up for tonight. A batch can take up
# to 24 hours (anthropic 2.25.0's own words), so the overnight job asks every ten minutes, for at most twelve hours,
# and what is not back by then waits for the morning staff.
POLL_SECONDS = 600
POLLS = 72
RECORDED = Path(__file__).with_name("recorded.json")
TRIAGE = "Sort this guest message as urgent or routine, and say why in one sentence."


@dataclass(frozen=True)
class GuestMessage:
    """One message from the day, with the hotel's own id for it. Given."""

    id: str
    text: str


@dataclass(frozen=True)
class Done:
    """A message the batch answered: the model's text."""

    text: str


@dataclass(frozen=True)
class NotDone:
    """A message the batch did not answer, and why: it goes to the morning staff."""

    reason: str


Outcome = Done | NotDone


class BatchNotEnded(Exception):
    """The batch was still running after the last poll."""


DAY = [
    GuestMessage("msg-0001", "The shower in room 12 is cold."),
    GuestMessage("msg-0002", "Can I have a late check-out on Sunday?"),
    GuestMessage("msg-0003", "There is water on the floor of the corridor."),
    GuestMessage("msg-0004", "Do you have a cot for a baby?"),
    GuestMessage("msg-0005", "Please tell me everything about the spa, the pool and the gym."),
    GuestMessage("msg-0006", "Thank you for a lovely stay."),
    GuestMessage("msg-0007", "My neighbour in room 9 keeps me awake, what should I do?"),
    GuestMessage("msg-0008", "Is the restaurant open on Monday?"),
]


def recorded_anthropic(routes: dict[str, list[str]]) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """An Anthropic client whose replies depend on the request: "<METHOD> <path>" names the replies, in turn, and
    the last answers any later request. A reply with "lines" is a JSONL file. Given: nothing to write."""
    replies = json.loads(RECORDED.read_text(encoding="utf-8"))
    sent: list[httpx2.Request] = []
    seen: dict[str, int] = {}

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        route = f"{request.method} {request.url.path}"
        seen[route] = seen.get(route, 0) + 1
        names = routes[route]
        reply = replies[names[min(seen[route], len(names)) - 1]]
        if "lines" in reply:
            content = "".join(json.dumps(line) + "\n" for line in reply["lines"])
            return httpx2.Response(reply["status"], headers=reply["headers"], content=content.encode())
        return httpx2.Response(reply["status"], headers=reply["headers"], json=reply["body"])

    http_client = httpx2.Client(transport=httpx2.MockTransport(answer))
    return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def recorded_openai_output(name: str) -> str:
    """The text of a recorded OpenAI batch output file, read through `client.files.content`. Given."""
    reply = json.loads(RECORDED.read_text(encoding="utf-8"))[name]
    content = "".join(json.dumps(line) + "\n" for line in reply["lines"]).encode()
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, headers=reply["headers"], content=content))
    http_client = httpx2.Client(transport=transport)
    client = openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0)
    return client.files.content("file_acme_recorded_out").text


def openai_input_lines(messages: Iterable[GuestMessage]) -> str:
    """The JSONL file of an OpenAI batch: one request per line, for the Responses API, each with the message's id as
    its `custom_id`. Uploaded with `client.files.create(file=..., purpose="batch")` and started with
    `client.batches.create(input_file_id=..., endpoint="/v1/responses", completion_window="24h")`. Given."""
    return "".join(
        json.dumps(
            {
                "custom_id": message.id,
                "method": "POST",
                "url": "/v1/responses",
                "body": {
                    "model": OPENAI_MODEL,
                    "instructions": TRIAGE,
                    "input": message.text,
                    "max_output_tokens": MAX_TOKENS,
                    "store": False,
                },
            }
        )
        + "\n"
        for message in messages
    )


def anthropic_requests(messages: Iterable[GuestMessage]) -> list[dict[str, Any]]:
    """One batch request per message: `custom_id` is the message's own id, and `params` is the request step 1.1 would
    send on its own: `model` ANTHROPIC_MODEL, `max_tokens` MAX_TOKENS, `system` TRIAGE, and the text as the one user
    message."""
    return [
        {
            "custom_id": message.id,
            "params": {
                "model": ANTHROPIC_MODEL,
                "max_tokens": MAX_TOKENS,
                "system": TRIAGE,
                "messages": [{"role": "user", "content": message.text}],
            },
        }
        for message in messages
    ]


def wait_until_ended(
    client: anthropic.Anthropic,
    batch_id: str,
    sleep: Callable[[float], None],
    polls: int = POLLS,
    every: float = POLL_SECONDS,
) -> MessageBatch:
    """Ask for the batch with `client.messages.batches.retrieve(batch_id)` until its `processing_status` is "ended",
    and return it. Sleep `every` seconds before each ask after the first, and ask at most `polls` times: when it has
    still not ended, raise BatchNotEnded("<batch_id> has not ended after <polls> polls")."""
    for poll in range(polls):
        if poll:
            sleep(every)
        batch = client.messages.batches.retrieve(batch_id)
        if batch.processing_status == "ended":
            return batch
    raise BatchNotEnded(f"{batch_id} has not ended after {polls} polls")


def anthropic_outcomes(results: Iterable[MessageBatchIndividualResponse]) -> dict[str, Outcome]:
    """Each result by its `custom_id`, whatever order the results come in.

    - "succeeded" with `stop_reason` "end_turn": Done(<the message's text blocks joined>), or NotDone("the reply
      holds no draft") when that text is empty or only spaces (step 3.1's rule).
    - "succeeded" with any other `stop_reason`, such as "max_tokens": NotDone("stopped: <stop_reason>"), because the
      reply is cut off or not an answer (step 2.3).
    - "errored": NotDone("errored: <the error's type>"), the type read from `result.error.error.type`.
    - "canceled" or "expired": NotDone("canceled") or NotDone("expired").
    """
    outcomes: dict[str, Outcome] = {}
    for item in results:
        result = item.result
        if result.type == "succeeded" and result.message.stop_reason != "end_turn":
            outcomes[item.custom_id] = NotDone(f"stopped: {result.message.stop_reason}")
        elif result.type == "succeeded":
            text = "".join(block.text for block in result.message.content if block.type == "text")
            outcomes[item.custom_id] = Done(text) if text.strip() else NotDone("the reply holds no draft")
        elif result.type == "errored":
            outcomes[item.custom_id] = NotDone(f"errored: {result.error.error.type}")
        else:
            outcomes[item.custom_id] = NotDone(result.type)
    return outcomes


def openai_outcomes(submitted: Iterable[str], output: str, errors: str) -> dict[str, Outcome]:
    """An outcome for every submitted custom id, from an OpenAI batch's two files.

    OpenAI writes the requests that ran to the output file (`output_file_id`) and the ones that failed to the error
    file (`error_file_id`), one JSON line each, with its `custom_id`, in any order; blank lines are skipped.
    - A line whose `error` is not null: NotDone("error: <its code>").
    - A line whose `response.status_code` is not 200: NotDone("status <status_code>").
    - Otherwise its `response.body` is a Response: "completed" with no refusal is Done(<its output_text>); a status
      other than "completed" is NotDone("<status>: <incomplete_details.reason>"), or NotDone("<status>") with no
      reason; a refusal in its output is NotDone("refused"); a completed reply with no text is NotDone("the reply
      holds no draft"); a body that is not a Response at all is NotDone("not a response").
    - A submitted id with no line in either file: NotDone("no result").
    """
    found: dict[str, Outcome] = {}
    for text in (output, errors):
        for line in text.splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            found[item["custom_id"]] = openai_line(item)
    return {custom_id: found.get(custom_id, NotDone("no result")) for custom_id in submitted}


def openai_line(item: dict[str, Any]) -> Outcome:
    """One line of either file, as openai_outcomes describes it."""
    if item.get("error"):
        return NotDone(f"error: {item['error'].get('code')}")
    if item["response"]["status_code"] != 200:
        return NotDone(f"status {item['response']['status_code']}")
    try:
        response = openai.types.responses.Response.model_validate(item["response"]["body"])
    except ValidationError:
        return NotDone("not a response")
    if response.status != "completed":
        reason = response.incomplete_details.reason if response.incomplete_details else None
        return NotDone(f"{response.status}: {reason}" if reason else str(response.status))
    for part in response.output:
        if part.type == "message" and any(content.type == "refusal" for content in part.content):
            return NotDone("refused")
    return Done(response.output_text) if response.output_text.strip() else NotDone("the reply holds no draft")


def overnight(
    client: anthropic.Anthropic, messages: list[GuestMessage], sleep: Callable[[float], None]
) -> dict[str, Outcome]:
    """The whole overnight job on Anthropic: create the batch, wait for it, read its results, and give every message
    an outcome: NotDone("no result") for one the results leave out, and NotDone("the batch had not ended") for every
    message when the polls run out. Given: nothing to write."""
    batch = client.messages.batches.create(requests=anthropic_requests(messages))  # type: ignore[arg-type]
    try:
        wait_until_ended(client, batch.id, sleep)
    except BatchNotEnded:
        return {message.id: NotDone("the batch had not ended") for message in messages}
    outcomes = anthropic_outcomes(client.messages.batches.results(batch.id))
    return {message.id: outcomes.get(message.id, NotDone("no result")) for message in messages}


ROUTES = {
    "POST /v1/messages/batches": ["batch_created"],
    "GET /v1/messages/batches/msgbatch_acme_recorded_01": ["batch_in_progress", "batch_in_progress", "batch_ended"],
    "GET /v1/messages/batches/msgbatch_acme_recorded_01/results": ["batch_results"],
}


if __name__ == "__main__":
    client, sent = recorded_anthropic(ROUTES)
    waits: list[float] = []
    for message_id, outcome in overnight(client, DAY, waits.append).items():
        print(message_id, outcome)
    print(f"{len(sent)} requests, and {len(waits)} waits of {POLL_SECONDS} seconds")
