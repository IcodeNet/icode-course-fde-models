"""Tests for step 7.4. Ollama is played by recorded replies (recorded.json, recorded_set.json) through httpx's
MockTransport: no Ollama, no network, no cost."""

import json

import pytest

from main import (
    MAX_TOKENS,
    MODEL,
    OLLAMA_URL,
    RULES,
    TEXT,
    Case,
    DeskError,
    Draft,
    OllamaDesk,
    Score,
    Triage,
    compare,
    contract_failures,
    ollama_scenario,
    recorded_ollama,
    score,
)

SORTED = Triage(intent="parking", urgent=True, room_number=None)
REPLY = "Hello, I am sorry about the barrier: a member of staff is on the way to open it."


def desk(*names: str):
    client, sent = recorded_ollama(*names)
    return OllamaDesk(client), sent


# The interface on a local model.


def test_a_triage_asks_for_the_schema_and_returns_our_triage():
    ollama_desk, sent = desk("triaged")
    triage = ollama_desk.triage(TEXT)
    assert type(triage) is Triage and triage == SORTED
    body = json.loads(sent[0].content)
    assert str(sent[0].url) == f"{OLLAMA_URL}/api/chat"
    assert (body["model"], body.get("format")) == (MODEL, Triage.model_json_schema())
    assert body["messages"][-1] == {"role": "user", "content": TEXT}


def test_a_reply_that_breaks_the_schema_it_was_asked_for_is_a_bad_reply():
    ollama_desk, _ = desk("not_a_triage")
    with pytest.raises(DeskError) as raised:
        ollama_desk.triage(TEXT)
    assert raised.value.kind == "bad_reply"


def test_a_draft_is_our_draft():
    ollama_desk, _ = desk("drafted")
    assert ollama_desk.draft(TEXT) == Draft(REPLY, "ollama", MODEL)


@pytest.mark.parametrize(
    ("name", "kind"), [("busy", "unavailable"), ("forbidden", "rejected"), ("cut_off", "bad_reply")]
)
def test_ollamas_errors_and_cut_off_replies_are_our_error(name, kind):
    for method in ("triage", "draft"):
        ollama_desk, _ = desk(name)
        with pytest.raises(DeskError) as raised:
            getattr(ollama_desk, method)(TEXT)
        assert raised.value.kind == kind


def refusing_client(error_class):
    import httpx
    import ollama

    def refuse(request):
        raise error_class("recorded failure", request=request)

    return ollama.Client(host=OLLAMA_URL, transport=httpx.MockTransport(refuse))


@pytest.mark.parametrize("method", ["triage", "draft", "stream"])
@pytest.mark.parametrize("error_name", ["ConnectError", "ReadTimeout", "RemoteProtocolError"])
def test_ollama_out_of_reach_is_unavailable_for_every_method(method, error_name):
    import httpx

    desk = OllamaDesk(refusing_client(getattr(httpx, error_name)))
    try:
        result = getattr(desk, method)(TEXT)
        if method == "stream":
            list(result)
    except Exception as error:
        raised = error
    else:
        pytest.fail("no error raised")
    assert isinstance(raised, DeskError), f"{type(raised).__name__} left the adapter"
    assert raised.kind == "unavailable"


@pytest.mark.parametrize("method", ["triage", "draft"])
def test_the_reply_is_limited_to_max_tokens(method):
    ollama_desk, sent = desk("triaged" if method == "triage" else "drafted")
    getattr(ollama_desk, method)(TEXT)
    assert json.loads(sent[0].content).get("options") == {"num_predict": MAX_TOKENS}


# Step 7.2's contract: kept, except where a local model has nothing to give.


def test_the_contract_shows_the_one_promise_a_local_model_cannot_keep():
    assert contract_failures(ollama_scenario) == ["a refusal is refused"]
    assert len(RULES) == 10


# Measuring it on the recorded set.


def test_score_counts_agreed_wrong_and_failed_once_each():
    cases = [Case(TEXT, SORTED), Case(TEXT, Triage(intent="other", urgent=False, room_number=None)), Case(TEXT, SORTED)]
    client, _ = recorded_ollama("triaged", "triaged", "not_a_triage")
    assert score(OllamaDesk(client), cases) == Score(agreed=1, wrong=1, failed=1)


def test_a_failed_triage_does_not_stop_the_count():
    cases = [Case(TEXT, SORTED)] * 3
    client, _ = recorded_ollama("not_a_triage", "busy", "triaged")
    try:
        result = score(OllamaDesk(client), cases)
    except DeskError:
        pytest.fail("a failed triage stopped the count")
    assert (result.failed, result.agreed, result.total) == (2, 1, 3)


def test_on_the_recorded_set_the_small_local_model_does_worse_than_the_hosted_one():
    local, hosted = compare()
    assert (local.total, hosted.total) == (10, 10)
    assert local == Score(agreed=6, wrong=2, failed=2)
    assert hosted == Score(agreed=9, wrong=1, failed=0)


@pytest.mark.parametrize("method", ["triage", "draft", "stream"])
def test_a_reply_that_is_not_json_is_a_bad_reply_and_does_not_stop_a_count(method):
    import httpx
    import ollama

    def garbled(request):
        if method == "stream":
            return httpx.Response(200, content=b'{"model": "llama3.2", "message": {"role": "assistant"\n')
        return httpx.Response(200, content=b"<html>not json</html>")

    desk = OllamaDesk(ollama.Client(host=OLLAMA_URL, transport=httpx.MockTransport(garbled)))
    try:
        result = getattr(desk, method)(TEXT)
        if method == "stream":
            list(result)
    except Exception as error:
        raised = error
    else:
        pytest.fail("no error raised")
    assert isinstance(raised, DeskError), f"{type(raised).__name__} left the adapter"
    assert raised.kind == "bad_reply"
    if method == "triage":
        assert score(desk, [Case(TEXT, SORTED)]) == Score(agreed=0, wrong=0, failed=1)


@pytest.mark.parametrize("method", ["triage", "draft", "stream"])
def test_a_reply_of_the_wrong_shape_is_a_bad_reply_and_does_not_stop_a_count(method):
    import httpx
    import ollama

    # JSON, but `content` is a number: the client's own models refuse it before the adapter reads a word.
    line = {"model": MODEL, "created_at": "2027-01-15T07:30:00Z", "message": {"role": "assistant", "content": 5}}

    def misshapen(request):
        if method == "stream":
            return httpx.Response(200, content=(json.dumps({**line, "done": False}) + "\n").encode())
        return httpx.Response(200, json={**line, "done": True, "done_reason": "stop"})

    desk = OllamaDesk(ollama.Client(host=OLLAMA_URL, transport=httpx.MockTransport(misshapen)))
    try:
        result = getattr(desk, method)(TEXT)
        if method == "stream":
            list(result)
    except Exception as error:
        raised = error
    else:
        pytest.fail("no error raised")
    assert isinstance(raised, DeskError), f"{type(raised).__name__} left the adapter"
    assert raised.kind == "bad_reply"
    if method == "triage":
        assert score(desk, [Case(TEXT, SORTED)]) == Score(agreed=0, wrong=0, failed=1)


def test_a_stream_cut_off_by_the_token_limit_is_a_bad_reply():
    import httpx
    import ollama

    def cut_off(request):
        lines = [
            {
                "model": MODEL,
                "created_at": "2027-01-15T07:30:00Z",
                "message": {"role": "assistant", "content": "Hello, "},
            },
            {
                "model": MODEL,
                "created_at": "2027-01-15T07:30:01Z",
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "done_reason": "length",
            },
        ]
        return httpx.Response(200, content="".join(json.dumps({"done": False, **i}) + "\n" for i in lines).encode())

    desk = OllamaDesk(ollama.Client(host=OLLAMA_URL, transport=httpx.MockTransport(cut_off)))
    pieces = []
    with pytest.raises(DeskError) as raised:
        for piece in desk.stream(TEXT):
            pieces.append(piece)
    assert raised.value.kind == "bad_reply" and pieces == ["Hello, "]
