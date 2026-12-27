"""Tests for step 4.3. The models are played by recorded streams (recorded.json): no network, no API key, no cost."""

import asyncio
import json

import httpx

from main import (
    End,
    anthropic_pieces,
    make_app,
    openai_pieces,
    recorded_anthropic,
    recorded_openai,
    relay,
    sse,
)

SUNDAY = "When does breakfast start on Sunday?"
TEXT = ["Hello Ada, ", "breakfast on Sunday ", "starts at 7:30 ", "in the river room."]


async def never() -> bool:
    return False


def after(count: int):
    """An is_disconnected that says the screen went away after it has been asked `count` times."""
    asked = {"times": 0}

    async def is_disconnected() -> bool:
        asked["times"] += 1
        return asked["times"] > count

    return is_disconnected


async def collect(pieces, is_disconnected) -> list[str]:
    return [line async for line in relay(pieces, is_disconnected)]


def parse(body: str) -> list[tuple[str, dict]]:
    """The events in a text/event-stream body, as the screen would read them."""
    events = []
    for block in body.split("\n\n"):
        if block:
            event_line, data_line = block.split("\n")
            assert event_line.startswith("event: ") and data_line.startswith("data: ")
            events.append((event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))))
    return events


# sse: one event on the wire.


def test_an_event_is_an_event_line_a_data_line_of_json_and_a_blank_line():
    assert sse("delta", {"text": "Hello"}) == 'event: delta\ndata: {"text": "Hello"}\n\n'


def test_a_line_break_in_the_text_stays_inside_the_one_data_line():
    assert sse("delta", {"text": "a\nb"}) == 'event: delta\ndata: {"text": "a\\nb"}\n\n'


# relay: pieces to events.


def test_every_delta_then_the_end_reaches_the_screen():
    client, wire = recorded_anthropic("answered")
    lines = asyncio.run(collect(anthropic_pieces(client, SUNDAY), never))
    assert parse("".join(lines)) == [
        *(("delta", {"text": text}) for text in TEXT),
        ("end", {"finished": True, "stopped_because": "end_turn", "input_tokens": 180, "output_tokens": 21}),
    ]
    assert (wire.read, wire.closed) == (wire.events, True)


def test_the_same_relay_serves_both_providers():
    client, _ = recorded_openai("openai_answered")
    lines = asyncio.run(collect(openai_pieces(client, SUNDAY), never))
    assert [data for _, data in parse("".join(lines))][:-1] == [{"text": text} for text in TEXT]


def test_when_the_screen_goes_away_nothing_more_is_sent_and_the_providers_stream_is_closed_at_once():
    async def run():
        client, wire = recorded_anthropic("answered")
        lines = await collect(anthropic_pieces(client, SUNDAY), after(1))
        # Checked before anything else is awaited: a stream left open would be closed only later, by Python.
        return lines, wire.closed, wire.read, wire.events

    lines, closed, read, events = asyncio.run(run())
    assert lines == [sse("delta", {"text": "Hello Ada, "})]
    assert closed is True
    assert read < events


def test_a_screen_gone_before_the_first_piece_gets_nothing():
    async def run():
        client, wire = recorded_anthropic("answered")
        return await collect(anthropic_pieces(client, SUNDAY), after(0)), wire.closed

    assert asyncio.run(run()) == ([], True)


def test_nothing_is_read_after_the_end():
    async def pieces():
        yield End(True, "end_turn", 1, 1)
        raise AssertionError("a piece after the end was read")

    lines = asyncio.run(collect(pieces(), never))
    assert lines == [
        sse("end", {"finished": True, "stopped_because": "end_turn", "input_tokens": 1, "output_tokens": 1})
    ]


def test_relay_closes_the_pieces_however_it_stops():
    closed: list[str] = []

    async def pieces():
        try:
            yield End(True, "end_turn", 1, 1)
            yield End(True, "end_turn", 2, 2)
        finally:
            closed.append("closed")

    async def run():
        await collect(pieces(), never)
        return list(closed)

    assert asyncio.run(run()) == ["closed"]


def test_an_error_event_reaches_the_screen_as_an_end_that_is_not_finished():
    client, wire = recorded_anthropic("overloaded_midway")
    lines = asyncio.run(collect(anthropic_pieces(client, SUNDAY), never))
    assert parse("".join(lines))[-1] == (
        "end",
        {"finished": False, "stopped_because": "error: overloaded_error", "input_tokens": 180, "output_tokens": 1},
    )
    assert wire.closed


def test_a_failed_openai_stream_keeps_its_code_and_its_tokens():
    client, _ = recorded_openai("openai_failed")
    lines = asyncio.run(collect(openai_pieces(client, SUNDAY), never))
    assert parse("".join(lines))[-1] == (
        "end",
        {"finished": False, "stopped_because": "failed: server_error", "input_tokens": 170, "output_tokens": 5},
    )


# The service, called the way a browser would, through FastAPI.


def post(app, json_body):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://desk.acme.example") as http:
            return await http.post("/drafts/stream", json=json_body)

    return asyncio.run(run())


def test_the_service_streams_the_draft_as_server_sent_events():
    client, wire = recorded_anthropic("two_lines")
    response = post(make_app(lambda text: anthropic_pieces(client, text)), {"text": SUNDAY})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert parse(response.text)[:2] == [
        ("delta", {"text": "Hello Ada,\n"}),
        ("delta", {"text": "breakfast starts at 7:30."}),
    ]
    assert wire.closed


def test_when_sending_to_the_screen_fails_the_providers_stream_is_closed_at_once():
    # The screen's connection fails while the service sends the second event: Starlette's own StreamingResponse would
    # leave relay to be closed later; the service's response closes it before the error leaves the app.
    async def run():
        client, wire = recorded_anthropic("answered")
        app = make_app(lambda text: anthropic_pieces(client, text))
        messages = [{"type": "http.request", "body": json.dumps({"text": SUNDAY}).encode(), "more_body": False}]
        bodies: list[bytes] = []

        async def receive():
            if messages:
                return messages.pop(0)
            await asyncio.Event().wait()

        async def send(message):
            if message["type"] == "http.response.body" and message.get("body"):
                if bodies:
                    raise OSError("the screen's connection is gone")
                bodies.append(message["body"])

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/drafts/stream",
            "raw_path": b"/drafts/stream",
            "query_string": b"",
            "headers": [(b"content-type", b"application/json"), (b"host", b"desk.acme.example")],
            "client": ("127.0.0.1", 50000),
            "server": ("desk.acme.example", 80),
            "root_path": "",
        }
        try:
            await app(scope, receive, send)
        except OSError:
            pass
        return bodies, wire.closed, wire.read, wire.events

    bodies, closed, read, events = asyncio.run(run())
    assert bodies == [sse("delta", {"text": "Hello Ada, "}).encode()]
    assert closed is True and read < events


def test_the_service_refuses_a_request_that_is_not_a_draft_request_and_calls_no_model():
    client, wire = recorded_anthropic("answered")
    app = make_app(lambda text: anthropic_pieces(client, text))
    assert post(app, {"text": ""}).status_code == 422
    assert post(app, {"text": SUNDAY, "room": "214"}).status_code == 422
    assert wire.read == 0
