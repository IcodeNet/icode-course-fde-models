"""Tests for step 7.1. Both providers are played by recorded replies (recorded.json): no network, no key, no cost."""

import json

import anthropic
import httpx2
import openai
import pytest

from main import (
    RECORDED,
    AnthropicDesk,
    DeskError,
    Draft,
    OpenAIDesk,
    Settings,
    Triage,
    make_desk,
    recorded_anthropic,
    recorded_openai,
)

TEXT = "The car park barrier is stuck and I cannot get out."
SORTED = Triage(intent="parking", urgent=True, room_number=None)
REPLY = "Hello, I am sorry about the barrier: a member of staff is on the way to open it."


def anthropic_desk(*names: str):
    client, sent = recorded_anthropic(*names)
    return AnthropicDesk(client, "claude-haiku-5-5"), sent


def openai_desk(*names: str):
    client, sent = recorded_openai(*names)
    return OpenAIDesk(client, "gpt-6.2-sol"), sent


def provider_free(value) -> bool:
    """True when nothing in the value comes from either SDK's modules."""
    return not type(value).__module__.startswith(("anthropic", "openai"))


# What comes out: the hotel's own types, whichever provider answered.


def test_the_anthropic_desk_returns_our_triage_and_draft():
    desk, sent = anthropic_desk("triaged", "drafted")
    triage, draft = desk.triage(TEXT), desk.draft(TEXT)
    assert type(triage) is Triage and triage == SORTED
    assert type(draft) is Draft and draft == Draft(REPLY, "anthropic", "claude-haiku-5-5")
    assert provider_free(triage) and provider_free(draft) and type(draft.text) is str
    assert [request.url.path for request in sent] == ["/v1/messages", "/v1/messages"]
    assert json.loads(sent[0].content)["messages"] == [{"role": "user", "content": TEXT}]


def test_the_openai_desk_returns_the_same_types():
    desk, sent = openai_desk("openai_triaged", "openai_drafted")
    triage, draft = desk.triage(TEXT), desk.draft(TEXT)
    assert type(triage) is Triage and triage == SORTED
    assert type(draft) is Draft and draft == Draft(REPLY, "openai", "gpt-6.2-sol")
    assert type(draft.text) is str
    assert all(json.loads(request.content)["store"] is False for request in sent)


def test_both_desks_stream_plain_text():
    for desk, _ in (anthropic_desk("anthropic_streamed"), openai_desk("openai_streamed")):
        pieces = list(desk.stream(TEXT))
        assert pieces and all(type(piece) is str for piece in pieces)


# What goes wrong: one error of our own, whichever provider failed.


@pytest.mark.parametrize(
    ("make", "name", "kind"),
    [
        (anthropic_desk, "overloaded", "unavailable"),
        (anthropic_desk, "unauthorized", "rejected"),
        (openai_desk, "openai_overloaded", "unavailable"),
        (openai_desk, "openai_unauthorized", "rejected"),
    ],
)
def test_a_provider_error_becomes_our_error_for_both_triage_and_draft(make, name, kind):
    for method in ("triage", "draft"):
        desk, _ = make(name)
        try:
            getattr(desk, method)(TEXT)
        except Exception as error:
            raised = error
        else:
            pytest.fail("no error raised")
        assert isinstance(raised, DeskError), f"{type(raised).__name__} left the adapter"
        assert raised.kind == kind and raised.provider == desk.provider
        assert not isinstance(raised, (anthropic.APIError, openai.APIError))


@pytest.mark.parametrize(
    ("make", "name", "kind"),
    [
        (anthropic_desk, "refused", "refused"),
        (anthropic_desk, "cut_off", "bad_reply"),
        (openai_desk, "openai_refused", "refused"),
        (openai_desk, "openai_incomplete", "bad_reply"),
    ],
)
def test_a_reply_that_is_not_a_whole_answer_is_our_error_too(make, name, kind):
    for method in ("triage", "draft"):
        desk, _ = make(name)
        with pytest.raises(DeskError) as raised:
            getattr(desk, method)(TEXT)
        assert raised.value.kind == kind


@pytest.mark.parametrize(("make", "name"), [(anthropic_desk, "not_a_triage"), (openai_desk, "openai_not_a_triage")])
def test_a_reply_that_does_not_fit_triage_is_a_bad_reply(make, name):
    desk, _ = make(name)
    with pytest.raises(DeskError) as raised:
        desk.triage(TEXT)
    assert raised.value.kind == "bad_reply"


# Chosen in settings.


def test_the_settings_choose_the_desk_and_its_model():
    claude, _ = recorded_anthropic("drafted")
    gpt, _ = recorded_openai("openai_drafted")
    first = make_desk(Settings(), claude, gpt)
    other = make_desk(Settings(provider="openai", model="gpt-6.2-sol"), claude, gpt)
    assert (type(first), first.model) == (AnthropicDesk, "claude-haiku-5-5")
    assert (type(other), other.model, other.draft(TEXT).provider) == (OpenAIDesk, "gpt-6.2-sol", "openai")


def test_the_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("ACME_DESK_PROVIDER", "openai")
    monkeypatch.setenv("ACME_DESK_MODEL", "gpt-6.2-sol")
    claude, _ = recorded_anthropic("drafted")
    gpt, _ = recorded_openai("openai_drafted")
    assert make_desk(Settings(), claude, gpt).draft(TEXT) == Draft(REPLY, "openai", "gpt-6.2-sol")


@pytest.mark.parametrize("method", ["triage", "draft"])
def test_a_refusal_written_as_text_is_refused_before_its_text_is_read(method):
    desk, _ = anthropic_desk("text_refusal")
    with pytest.raises(DeskError) as raised:
        getattr(desk, method)(TEXT)
    assert raised.value.kind == "refused"


@pytest.mark.parametrize(("make", "name"), [(anthropic_desk, "empty_draft"), (openai_desk, "openai_empty")])
def test_a_draft_with_no_text_is_a_bad_reply(make, name):
    desk, _ = make(name)
    with pytest.raises(DeskError) as raised:
        desk.draft(TEXT)
    assert raised.value.kind == "bad_reply"


@pytest.mark.parametrize(
    ("make", "name", "kind"),
    [
        (anthropic_desk, "anthropic_overloaded_midway", "unavailable"),
        (openai_desk, "openai_failed_midway", "unavailable"),
        (openai_desk, "openai_streamed_refusal", "refused"),
    ],
)
def test_a_stream_that_fails_or_refuses_says_which(make, name, kind):
    desk, _ = make(name)
    with pytest.raises(DeskError) as raised:
        list(desk.stream(TEXT))
    assert raised.value.kind == kind


def test_the_triage_asks_for_the_schema_the_sdk_would_send():
    desk, sent = anthropic_desk("triaged")
    desk.triage(TEXT)
    sent_format = json.loads(sent[0].content)["output_config"]["format"]
    assert sent_format == {"type": "json_schema", "schema": anthropic.transform_schema(Triage)}


def test_the_given_rule_keeps_module_5s_statuses():
    from main import kind_of_status

    assert [kind_of_status(status) for status in (408, 409, 429, 500, 503, 529)] == ["unavailable"] * 6
    assert [kind_of_status(status) for status in (400, 401, 403, 404)] == ["rejected"] * 4


@pytest.mark.parametrize(
    ("make", "name", "endpoint"),
    [
        (openai_desk, "openai_failed_midway", "responses"),
        (openai_desk, "openai_streamed_refusal", "responses"),
        (anthropic_desk, "anthropic_overloaded_midway", "messages"),
    ],
)
def test_a_stream_that_ends_in_our_error_is_closed_first(make, name, endpoint):
    desk, _ = make(name)
    resource = getattr(desk.client, endpoint)
    streams = []
    real = resource.create

    closed = []

    def keeping(**kwargs):
        stream = real(**kwargs)
        streams.append(stream)
        close = stream.close
        stream.close = lambda: (closed.append(True), close())[1]  # type: ignore[method-assign]
        return stream

    resource.create = keeping
    with pytest.raises(DeskError):
        list(desk.stream(TEXT))
    assert streams and closed, "the stream was not closed before the error left the adapter"


# The given stream readers and error mapping, on replies changed from the recorded ones.


def played(reply) -> httpx2.Client:
    """An httpx2 client that answers every request with one stream, in the wire format recorded() uses."""
    wire = "".join(f"event: {e['event']}\ndata: {json.dumps(e['data'])}\n\n" for e in reply["events"])
    return httpx2.Client(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, headers=reply["headers"], content=wire))
    )


def changed(name: str):
    return json.loads(json.dumps(json.loads(RECORDED.read_text(encoding="utf-8"))[name]))


def test_an_openai_stream_cut_off_by_the_token_limit_is_a_bad_reply():
    reply = changed("openai_streamed")
    last = reply["events"][-1]
    last["event"] = last["data"]["type"] = "response.incomplete"
    last["data"]["response"].update(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
    client = openai.OpenAI(api_key="test-key-not-real", http_client=played(reply), max_retries=0)
    with pytest.raises(DeskError) as raised:
        list(OpenAIDesk(client, "gpt-6.2-sol").stream(TEXT))
    assert raised.value.kind == "bad_reply"


@pytest.mark.parametrize(("stop_reason", "kind"), [("max_tokens", "bad_reply"), ("refusal", "refused")])
def test_an_anthropic_stream_is_judged_by_its_stop_reason(stop_reason, kind):
    reply = changed("anthropic_streamed")
    for event in reply["events"]:
        if event["event"] == "message_delta":
            event["data"]["delta"]["stop_reason"] = stop_reason
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=played(reply), max_retries=0)
    with pytest.raises(DeskError) as raised:
        list(AnthropicDesk(client, "claude-haiku-5-5").stream(TEXT))
    assert raised.value.kind == kind


@pytest.mark.parametrize("method", ["triage", "draft", "stream"])
@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_a_provider_out_of_reach_is_unavailable(provider, method):
    def refuse(request):
        raise httpx2.ConnectError("recorded failure", request=request)

    http_client = httpx2.Client(transport=httpx2.MockTransport(refuse))
    if provider == "anthropic":
        desk = AnthropicDesk(
            anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0), "claude-haiku-5-5"
        )
    else:
        desk = OpenAIDesk(
            openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=0), "gpt-6.2-sol"
        )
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
