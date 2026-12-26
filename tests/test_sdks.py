"""The SDK behaviour that the lessons state, checked with the pinned SDKs and fake transports: no network, no key."""

import json

import anthropic
import httpx2
import openai
import pytest
from pydantic import BaseModel


class Triage(BaseModel):
    intent: str
    urgent: bool


def fake(status=200, body=None, sent=None):
    def answer(request):
        if sent is not None:
            sent.append(request)
        return httpx2.Response(status, json=body or {})

    return httpx2.Client(transport=httpx2.MockTransport(answer))


ANTHROPIC_REPLY = {
    "id": "msg_acme_test",
    "type": "message",
    "role": "assistant",
    "model": "claude-haiku-5-5",
    "content": [{"type": "text", "text": '{"intent": "parking", "urgent": false}'}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 12, "output_tokens": 9},
}
OPENAI_REPLY = {
    "id": "resp_acme_test",
    "object": "response",
    "created_at": 1767225600,
    "model": "gpt-6.2-sol",
    "status": "completed",
    "output": [
        {
            "type": "message",
            "id": "msg_acme_test",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": '{"intent": "parking", "urgent": false}', "annotations": []}],
        }
    ],
    "usage": {
        "input_tokens": 12,
        "output_tokens": 9,
        "total_tokens": 21,
        "input_tokens_details": {"cached_tokens": 0},
        "output_tokens_details": {"reasoning_tokens": 0},
    },
}


def test_both_sdks_retry_twice_by_default_and_wait_up_to_ten_minutes_for_a_reply():
    for sdk in (anthropic, openai):
        assert sdk.DEFAULT_MAX_RETRIES == 2
        assert sdk.DEFAULT_TIMEOUT.connect == 5.0
        assert sdk.DEFAULT_TIMEOUT.read == 600


def test_both_sdks_take_an_httpx2_client_the_anthropic_sdk_refuses_an_httpx_one():
    import httpx

    for client_class in (anthropic.Anthropic, openai.OpenAI):
        client_class(api_key="test-key-not-real", http_client=fake())
    with pytest.raises(TypeError, match="this SDK uses `httpx2`"):
        anthropic.Anthropic(api_key="test-key-not-real", http_client=httpx.Client())
    # The OpenAI SDK accepts one at run time, as a temporary escape hatch that its own typing does not allow.
    openai.OpenAI(api_key="test-key-not-real", http_client=httpx.Client())  # type: ignore[arg-type]


def test_a_fake_made_with_httpx_does_not_see_the_default_client(monkeypatch):
    import httpx

    seen_by_httpx, seen_by_httpx2 = [], []
    # What a patching mock such as RESPX does to httpx, and the same patch on httpx2, which refuses the connection.
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, request: seen_by_httpx.append(request))

    def refuse(self, request):
        seen_by_httpx2.append(request)
        raise httpx2.ConnectError("connection refused", request=request)

    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", refuse)
    client = anthropic.Anthropic(api_key="test-key-not-real", max_retries=0)
    with pytest.raises(anthropic.APIConnectionError):
        client.messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    assert seen_by_httpx == []
    assert len(seen_by_httpx2) == 1


def test_the_anthropic_sdk_sends_the_key_as_a_bearer_token_and_names_the_api_version():
    sent = []
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=fake(body=ANTHROPIC_REPLY, sent=sent))
    client.messages.create(model="claude-haiku-5-5", max_tokens=50, messages=[{"role": "user", "content": "Hello"}])
    assert sent[0].url == httpx2.URL("https://api.anthropic.com/v1/messages")
    assert sent[0].headers["authorization"] == "Bearer test-key-not-real"
    assert sent[0].headers["anthropic-version"] == "2026-10-21"


def test_with_no_key_the_anthropic_sdk_refuses_to_send_the_request(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    sent = []
    # An explicit key stops the SDK looking for other credentials; clearing it leaves none.
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=fake(body=ANTHROPIC_REPLY, sent=sent))
    client.api_key = None
    assert client.auth_token is None
    with pytest.raises(TypeError, match="Could not resolve authentication method"):
        client.messages.create(model="claude-haiku-5-5", max_tokens=50, messages=[{"role": "user", "content": "Hi"}])
    assert sent == []


def test_with_no_key_the_openai_sdk_refuses_to_make_a_client(monkeypatch):
    for name in ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(openai.OpenAIError, match="Missing credentials"):
        openai.OpenAI(http_client=fake(body=OPENAI_REPLY))


def test_anthropic_structured_output_sends_a_json_schema_in_output_config():
    sent = []
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=fake(body=ANTHROPIC_REPLY, sent=sent))
    reply = client.messages.parse(
        model="claude-haiku-5-5",
        max_tokens=50,
        messages=[{"role": "user", "content": "Parking?"}],
        output_format=Triage,
    )
    assert reply.parsed_output == Triage(intent="parking", urgent=False)
    schema = json.loads(sent[0].content)["output_config"]["format"]
    assert schema["type"] == "json_schema"
    assert schema["schema"]["additionalProperties"] is False
    assert schema["schema"]["required"] == ["intent", "urgent"]


def test_openai_structured_output_sends_a_strict_json_schema_to_the_responses_api():
    sent = []
    client = openai.OpenAI(api_key="test-key-not-real", http_client=fake(body=OPENAI_REPLY, sent=sent))
    reply = client.responses.parse(model="gpt-6.2-sol", input="Parking?", text_format=Triage)
    assert reply.output_parsed == Triage(intent="parking", urgent=False)
    assert sent[0].url == httpx2.URL("https://api.openai.com/v1/responses")
    text_format = json.loads(sent[0].content)["text"]["format"]
    assert text_format["type"] == "json_schema" and text_format["strict"] is True
    assert reply.usage is not None and reply.usage.total_tokens == 21


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, anthropic.BadRequestError),
        (401, anthropic.AuthenticationError),
        (429, anthropic.RateLimitError),
        (500, anthropic.InternalServerError),
        (529, anthropic.OverloadedError),
    ],
)
def test_each_error_status_has_its_own_class_and_all_are_api_status_errors(status, error):
    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=fake(status, {"type": "error", "error": {"type": "api_error", "message": "Recorded"}}),
        max_retries=0,
    )
    with pytest.raises(error) as raised:
        client.messages.create(model="claude-haiku-5-5", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    assert isinstance(raised.value, anthropic.APIStatusError) and raised.value.status_code == status


def test_a_timeout_is_a_kind_of_connection_error():
    assert issubclass(anthropic.APITimeoutError, anthropic.APIConnectionError)
    assert issubclass(openai.APITimeoutError, openai.APIConnectionError)


def test_a_stream_that_breaks_midway_raises_a_connection_error_and_is_not_sent_again():
    events = (
        b"event: message_start\n"
        b'data: {"type": "message_start", "message": {"id": "msg_acme_test", "type": "message", "role": "assistant", '
        b'"model": "claude-haiku-5-5", "content": [], "stop_reason": null, "stop_sequence": null, '
        b'"usage": {"input_tokens": 12, "output_tokens": 1}}}\n\n'
        b"event: content_block_start\n"
        b'data: {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}\n\n'
        b"event: content_block_delta\n"
        b'data: {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Parking is"}}\n\n'
    )

    class Breaks(httpx2.SyncByteStream):
        def __iter__(self):
            yield events
            raise httpx2.ReadError("connection lost")

    sent = []

    def answer(request):
        sent.append(request)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=Breaks())

    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(answer)), max_retries=2
    )
    texts = []
    with pytest.raises(anthropic.APIConnectionError):
        with client.messages.stream(
            model="claude-haiku-5-5", max_tokens=50, messages=[{"role": "user", "content": "Parking?"}]
        ) as stream:
            for text in stream.text_stream:
                texts.append(text)
    assert texts == ["Parking is"]
    assert len(sent) == 1
