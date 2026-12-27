"""The SDK behaviour that the lessons state, checked with the pinned SDKs and fake transports: no network, no key."""

import asyncio
import importlib
import inspect
import json
import os
import typing

import anthropic
import httpx2
import openai
import pydantic
import pytest
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator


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
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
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
    # An explicit key stops the SDK looking for another key, token or profile; clearing it leaves none.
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


# Module 1: what the lessons state about requests, replies, credentials and conversations.


def anthropic_client(sent=None, body=None, headers=None):
    def answer(request):
        if sent is not None:
            sent.append(request)
        return httpx2.Response(200, headers=headers or {}, json=body or ANTHROPIC_REPLY)

    return anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(answer)), max_retries=0
    )


def openai_client(sent=None, body=None, headers=None):
    reply = body or {**OPENAI_REPLY, "parallel_tool_calls": True, "tool_choice": "auto", "tools": []}

    def answer(request):
        if sent is not None:
            sent.append(request)
        return httpx2.Response(200, headers=headers or {}, json=reply)

    return openai.OpenAI(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(answer)), max_retries=0
    )


def test_the_messages_api_has_eight_stop_reasons():
    assert typing.get_args(anthropic.types.StopReason) == (
        "end_turn",
        "max_tokens",
        "stop_sequence",
        "tool_use",
        "pause_turn",
        "refusal",
        "model_context_window_exceeded",
        "schema_enforcement_failed",
    )


def test_messages_create_takes_no_temperature_and_only_the_beta_api_keeps_a_thread():
    client = anthropic_client()
    parameters = inspect.signature(client.messages.create).parameters
    assert not {"temperature", "top_p", "top_k", "thread"} & set(parameters)
    assert {"model", "max_tokens", "system", "messages", "metadata", "inference_geo"} <= set(parameters)
    assert "thread" in inspect.signature(client.beta.messages.create).parameters


def test_both_sdks_say_which_computer_and_python_sent_each_request():
    sent = []
    anthropic_client(sent).messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    openai_client(sent).responses.create(model="m", input="Hi")
    for request in sent:
        for header in ("user-agent", "x-stainless-os", "x-stainless-arch", "x-stainless-runtime-version"):
            assert request.headers[header]


def test_each_sdk_reads_its_own_request_id_header():
    message = anthropic_client(headers={"request-id": "req_acme_a"}).messages.create(
        model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]
    )
    response = openai_client(headers={"x-request-id": "req_acme_o"}).responses.create(model="m", input="Hi")
    assert (message._request_id, response._request_id) == ("req_acme_a", "req_acme_o")
    with pytest.raises(AttributeError):
        _ = anthropic.types.Message.model_validate(ANTHROPIC_REPLY)._request_id


def test_to_param_turns_a_reply_into_a_turn_to_send_back():
    message = anthropic.types.Message.model_validate(ANTHROPIC_REPLY)
    sent = []
    anthropic_client(sent).messages.create(
        model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}, message.to_param()]
    )
    assert json.loads(sent[0].content)["messages"][1] == {
        "role": "assistant",
        "content": [{"type": "text", "text": '{"intent": "parking", "urgent": false}'}],
    }


def test_output_text_reads_message_text_only_and_ignores_the_status():
    body = {
        **OPENAI_REPLY,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "output": [
            {
                "type": "reasoning",
                "id": "rs_acme_test",
                "summary": [{"type": "summary_text", "text": "Working it out."}],
                "content": [{"type": "reasoning_text", "text": "Thinking."}],
            },
            {
                "type": "message",
                "id": "msg_acme_test",
                "role": "assistant",
                "status": "incomplete",
                "content": [
                    {"type": "refusal", "refusal": "No."},
                    {"type": "output_text", "text": "Half a", "annotations": []},
                ],
            },
        ],
    }
    response = openai.types.responses.Response.model_validate(body)
    assert response.output_text == "Half a"


def test_previous_response_id_none_sends_null_and_omit_leaves_it_out():
    sent = []
    client = openai_client(sent)
    client.responses.create(model="m", input="Hi", previous_response_id=None)
    client.responses.create(model="m", input="Hi", previous_response_id=openai.omit)
    assert json.loads(sent[0].content)["previous_response_id"] is None
    assert "previous_response_id" not in json.loads(sent[1].content)


def test_the_anthropic_sdk_wraps_an_error_raised_in_the_transport_and_the_openai_sdk_does_not():
    class NoRecording(Exception):
        pass

    def refuse(request):
        raise NoRecording("no recording")

    fake = httpx2.Client(transport=httpx2.MockTransport(refuse))
    with pytest.raises(anthropic.APIConnectionError) as raised:
        anthropic.Anthropic(api_key="test-key-not-real", http_client=fake, max_retries=0).messages.create(
            model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]
        )
    assert isinstance(raised.value.__cause__, NoRecording)
    # With its default retries, the Anthropic SDK sends the request three times before it raises.
    calls = []

    def count(request):
        calls.append(request)
        raise NoRecording("no recording")

    counting = httpx2.Client(transport=httpx2.MockTransport(count))
    with pytest.raises(anthropic.APIConnectionError):
        anthropic.Anthropic(api_key="test-key-not-real", http_client=counting).messages.create(
            model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]
        )
    assert len(calls) == 3
    # The OpenAI SDK lets the transport's own error through as it is.
    with pytest.raises(NoRecording):
        openai.OpenAI(api_key="test-key-not-real", http_client=fake, max_retries=0).responses.create(
            model="m", input="Hi"
        )


@pytest.fixture
def credentials_everywhere(monkeypatch, tmp_path):
    """A computer with every Anthropic credential the SDK can find: a token, a profile and a config folder."""
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENAI_ADMIN_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token-test-not-real")
    monkeypatch.setenv("ANTHROPIC_PROFILE", "front-desk")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    return tmp_path


def test_an_explicit_key_stops_the_anthropic_sdk_looking_for_any_other_credential(credentials_everywhere):
    client = anthropic_client()
    assert (client.api_key, client.auth_token, client.credentials) == ("test-key-not-real", None, None)


def test_without_a_key_the_anthropic_sdk_uses_the_token_then_looks_for_the_profile(credentials_everywhere, monkeypatch):
    fake_transport = httpx2.Client(transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json={})))
    assert anthropic.Anthropic(http_client=fake_transport).auth_token == "token-test-not-real"
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN")
    # With no key and no token, it reads the profile that ANTHROPIC_PROFILE names, in ANTHROPIC_CONFIG_DIR.
    with pytest.raises(anthropic.AnthropicError, match="configs/front-desk.json"):
        anthropic.Anthropic(http_client=fake_transport)
    monkeypatch.delenv("ANTHROPIC_PROFILE")
    with pytest.raises(anthropic.AnthropicError, match="configs/default.json"):
        anthropic.Anthropic(http_client=fake_transport)


def test_the_openai_sdk_reads_the_admin_key_even_with_an_explicit_key_and_sends_the_key(monkeypatch):
    monkeypatch.setenv("OPENAI_ADMIN_KEY", "admin-test-not-real")
    sent = []
    client = openai_client(sent)
    assert client.admin_api_key == "admin-test-not-real"
    client.responses.create(model="m", input="Hi")
    assert sent[0].headers["authorization"] == "Bearer test-key-not-real"


def test_with_a_key_in_code_both_sdks_still_take_the_host_and_headers_from_the_environment(monkeypatch):
    # An explicit key stops the look-up for another key, token or profile, not for these: an Authorization line in a
    # custom-headers variable is what is sent, and a base URL variable moves the host, the key with it.
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "Authorization: Bearer ambient-test-not-real")
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "Authorization: Bearer ambient-test-not-real")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://elsewhere.example/v1")
    sent = []
    anthropic_client(sent).messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    openai_client(sent).responses.create(model="m", input="Hi")
    assert [str(request.url) for request in sent] == [
        "https://elsewhere.example/v1/messages",
        "https://elsewhere.example/v1/responses",
    ]
    assert [request.headers["authorization"] for request in sent] == ["Bearer ambient-test-not-real"] * 2


def test_a_base_url_in_code_wins_over_the_variable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://elsewhere.example/v1")
    fake_transport = httpx2.Client(transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json={})))
    client = anthropic.Anthropic(api_key="k", base_url="https://api.anthropic.com", http_client=fake_transport)
    other = openai.OpenAI(api_key="k", base_url="https://api.openai.com/v1", http_client=fake_transport)
    assert (str(client.base_url), str(other.base_url)) == ("https://api.anthropic.com", "https://api.openai.com/v1/")


@pytest.mark.parametrize(
    ("module", "text"),
    [
        # Step 1.1: what metadata.user_id may hold, and how the total input is counted.
        (
            "anthropic.types.metadata_param",
            "Do not include any identifying information such as\n    name, email address",
        ),
        ("anthropic.types.message", "Total input tokens in a request is the summation of `input_tokens`"),
        (
            "anthropic.types.message_create_params",
            "Consecutive `user` or `assistant` turns\n    in your request will be combined",
        ),
        # Step 1.2: store's default, and what input_tokens_details is.
        ("openai.types.responses.response_create_params", "Defaults to true when omitted"),
        ("openai.types.responses.response_create_params", "stored for\n    at least 30 days"),
        ("openai.types.responses.response_usage", "A detailed breakdown of the input tokens."),
        # Step 1.4: instructions with previous_response_id, and a conversation with it.
        (
            "openai.types.responses.response_create_params",
            "the instructions from a previous\n    response will not be carried over",
        ),
        ("openai.types.responses.response", "Cannot be used in conjunction with `conversation`."),
        ("anthropic.types.beta.beta_message_thread_param", "Server-held conversation state"),
        ("openai.types.responses.response_create_params", "Use this to create multi-turn conversations."),
    ],
)
def test_the_sdks_own_descriptions_say_what_the_lessons_quote(module, text):
    assert text in inspect.getsource(importlib.import_module(module))


# Module 2: what the lessons state about structured output, read from anthropic 2.25.0 and openai 3.76.1.


class Sorted(BaseModel):
    """A guest message sorted for the front desk."""

    model_config = ConfigDict(extra="forbid", strict=True)
    intent: typing.Literal["parking", "other"]
    urgent: bool
    room_number: str | None


class WithDefaults(BaseModel):
    note: str | None = None
    nights: int = 1


class AllowsExtras(BaseModel):
    model_config = ConfigDict(extra="allow")
    intent: str


class Constrained(BaseModel):
    nights: int = Field(ge=1, le=30)
    code: str = Field(pattern=r"^ACME-\d+$", max_length=12)


class NeedsContext(BaseModel):
    room_number: str

    @field_validator("room_number")
    @classmethod
    def room_exists(cls, room: str, info: ValidationInfo) -> str:
        if not info.context:
            raise ValueError("no hotel facts")
        return room


def anthropic_schema(model, text='{"intent": "other"}', stop_reason="end_turn"):
    """The schema messages.parse sends for a class, and its result or the error it raises."""
    sent = []
    body = {**ANTHROPIC_REPLY, "content": [{"type": "text", "text": text}], "stop_reason": stop_reason}
    try:
        result = anthropic_client(sent, body=body).messages.parse(
            model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}], output_format=model
        )
    except pydantic.ValidationError as error:
        result = error
    return json.loads(sent[0].content)["output_config"]["format"]["schema"], result


def openai_schema(model, parts=None, status="completed"):
    """The text.format responses.parse sends for a class, and its result or the error it raises."""
    sent = []
    message = {**OPENAI_REPLY["output"][0], "content": parts or [{"type": "refusal", "refusal": "No."}]}
    body = {**OPENAI_REPLY, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "output": [message]}
    body["status"] = status
    try:
        result = openai_client(sent, body=body).responses.parse(model="m", input="Hi", text_format=model)
    except pydantic.ValidationError as error:
        result = error
    return json.loads(sent[0].content)["text"]["format"], result


def test_anthropic_parse_takes_required_from_the_class_and_moves_a_default_into_the_description():
    schema, _ = anthropic_schema(WithDefaults)
    assert "required" not in schema
    assert schema["properties"]["note"]["description"] == "{default: None}"
    assert schema["properties"]["nights"]["description"] == "{default: 1}"


def test_anthropic_parse_closes_every_object_whatever_the_class_says_about_extra_fields():
    schema, result = anthropic_schema(AllowsExtras, text='{"intent": "other", "spa": "late"}')
    assert schema["additionalProperties"] is False
    # The class is what checks the reply: one that allows extra fields keeps them.
    assert result.parsed_output.model_extra == {"spa": "late"}


def test_anthropic_parse_moves_constraints_into_the_description():
    schema, _ = anthropic_schema(Constrained)
    nights, code = schema["properties"]["nights"], schema["properties"]["code"]
    assert "minimum" not in nights and nights["description"] == "{maximum: 30, minimum: 1}"
    assert "pattern" not in code and code["description"] == "{maxLength: 12, pattern: ^ACME-\\d+$}"


def test_anthropic_parse_sends_the_class_docstring_as_the_description():
    schema, _ = anthropic_schema(Sorted)
    assert schema["description"] == Sorted.__doc__


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
def test_anthropic_parse_validates_the_text_whatever_the_stop_reason(stop_reason):
    _, result = anthropic_schema(Sorted, text='{"intent": "parking", "urg', stop_reason=stop_reason)
    assert isinstance(result, pydantic.ValidationError)


def test_transform_schema_is_what_anthropic_parse_sends():
    schema, _ = anthropic_schema(Sorted)
    assert schema == anthropic.transform_schema(Sorted)


def test_openai_parse_sends_a_strict_schema_named_after_the_class():
    text_format, _ = openai_schema(Sorted)
    assert (text_format["type"], text_format["name"], text_format["strict"]) == ("json_schema", "Sorted", True)
    # A class with every field required, no defaults and no extra fields goes through unchanged.
    assert text_format["schema"] == Sorted.model_json_schema()


def test_openai_parse_makes_every_field_required_drops_a_none_default_and_keeps_another():
    schema = openai_schema(WithDefaults)[0]["schema"]
    assert schema["required"] == ["note", "nights"]
    assert "default" not in schema["properties"]["note"]
    assert schema["properties"]["nights"]["default"] == 1
    assert schema["additionalProperties"] is False


def test_openai_parse_keeps_a_class_open_to_extra_fields_open():
    assert openai_schema(AllowsExtras)[0]["schema"]["additionalProperties"] is True


def test_openai_output_parsed_is_none_for_a_refusal():
    _, result = openai_schema(Sorted)
    assert result.output_parsed is None


def test_openai_parse_validates_the_text_whatever_the_status():
    parts = [{"type": "output_text", "text": '{"intent": "parking", "urg', "annotations": []}]
    _, result = openai_schema(Sorted, parts=parts, status="incomplete")
    assert isinstance(result, pydantic.ValidationError)


def test_a_validator_that_needs_context_fails_inside_parse_with_both_sdks():
    _, from_anthropic = anthropic_schema(NeedsContext, text='{"room_number": "214"}')
    parts = [{"type": "output_text", "text": '{"room_number": "214"}', "annotations": []}]
    _, from_openai = openai_schema(NeedsContext, parts=parts)
    for result in (from_anthropic, from_openai):
        assert isinstance(result, pydantic.ValidationError) and "no hotel facts" in str(result)


@pytest.mark.parametrize(
    ("module", "text"),
    [
        # Step 2.1: what the SDK does with the keywords it treats as unsupported.
        ("anthropic.lib._parse._transform", "so that the model *might* follow them"),
        ("anthropic.lib._parse._transform", 'strict_schema["additionalProperties"] = False'),
        # Step 2.1: parse reads every text block, and parsed_output is the first that parsed.
        ("anthropic.lib._parse._response", '"parsed_output": parse_text(content.text, output_format)'),
        # Step 2.2: strict is always true for a text_format, and phases other than the final answer are not parsed.
        ("openai.lib._parsing._responses", '"strict": True,'),
        ("openai.lib._parsing._responses", 'if phase is not None and phase != "final_answer":'),
        # Step 2.3: what schema_enforcement_failed and refusal mean.
        (
            "anthropic.types.message",
            "The model's output didn't match the schema of\n      your output format or strict tool. Discard the"
            " response",
        ),
        ("anthropic.types.message", "Streaming classifiers intervened to handle a possible policy\n      violation."),
        # Step 2.3: the SDK's own retries look at the status, not at the reply's text.
        ("anthropic._base_client", "if response.status_code == 429:"),
    ],
)
def test_the_sdks_own_source_says_what_module_2_quotes(module, text):
    assert text in inspect.getsource(importlib.import_module(module))


def test_an_incomplete_response_names_its_reason():
    reasons = typing.get_args(
        typing.get_args(openai.types.responses.response.IncompleteDetails.model_fields["reason"].annotation)[0]
    )
    assert {"max_output_tokens", "content_filter"} <= set(reasons)


# Module 3: what the lessons state about tool use, read from anthropic 2.25.0 and openai 3.76.1.


def test_a_tool_use_block_holds_an_id_a_name_and_its_input_already_read_into_a_dictionary():
    body = {
        **ANTHROPIC_REPLY,
        "content": [
            {"type": "tool_use", "id": "toolu_acme_test", "name": "breakfast_times", "input": {"day": "sunday"}}
        ],
        "stop_reason": "tool_use",
    }
    message = anthropic_client(body=body).messages.create(
        model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]
    )
    block = message.content[0]
    assert (block.type, block.id, block.name, block.input) == (
        "tool_use",
        "toolu_acme_test",
        "breakfast_times",
        {"day": "sunday"},
    )
    # to_param sends it back as it came, for the turn that the tool_result answers.
    sent = []
    anthropic_client(sent).messages.create(
        model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}, message.to_param()]
    )
    assert json.loads(sent[0].content)["messages"][1]["content"] == [
        {"type": "tool_use", "id": "toolu_acme_test", "name": "breakfast_times", "input": {"day": "sunday"}}
    ]


def test_the_anthropic_sdk_sends_tools_tool_choice_and_tool_results_as_given():
    sent = []
    tool = {"name": "t", "description": "d", "input_schema": {"type": "object"}, "strict": True}
    result = {"type": "tool_result", "tool_use_id": "toolu_acme_test", "content": "x", "is_error": True}
    anthropic_client(sent).messages.create(
        model="m",
        max_tokens=5,
        messages=[{"role": "user", "content": [result]}],
        tools=[tool],
        tool_choice={"type": "none"},
    )
    body = json.loads(sent[0].content)
    assert (body["tools"], body["tool_choice"], body["messages"][0]["content"]) == ([tool], {"type": "none"}, [result])


def test_tool_param_and_tool_result_have_the_fields_the_lessons_use():
    assert {"name", "description", "input_schema", "strict"} <= set(anthropic.types.ToolParam.__annotations__)
    assert {"tool_use_id", "content", "is_error"} <= set(anthropic.types.ToolResultBlockParam.__annotations__)


def test_a_function_call_carries_its_arguments_as_a_string_and_its_own_call_id():
    fields = openai.types.responses.ResponseFunctionToolCall.model_fields
    assert fields["arguments"].annotation is str and fields["call_id"].annotation is str
    call = openai.types.responses.ResponseFunctionToolCall(
        type="function_call", call_id="call_acme_test", name="t", arguments="day: sunday"
    )
    assert call.arguments == "day: sunday"  # not checked: any text is accepted


def test_a_function_call_output_has_no_error_flag():
    from openai.types.responses.response_input_item_param import FunctionCallOutput

    assert "is_error" not in FunctionCallOutput.__annotations__
    assert {"type", "call_id", "output"} <= set(FunctionCallOutput.__annotations__)


def test_the_openai_sdk_sends_function_tools_and_outputs_as_given():
    sent = []
    tool = {"type": "function", "name": "t", "description": "d", "parameters": {"type": "object"}, "strict": True}
    items = [
        {"role": "user", "content": "Hi"},
        {"type": "function_call", "call_id": "call_acme_test", "name": "t", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "call_acme_test", "output": "x"},
    ]
    openai_client(sent).responses.create(model="m", input=items, tools=[tool], store=False)
    body = json.loads(sent[0].content)
    assert (body["tools"], body["input"], body["store"]) == ([tool], items, False)


@pytest.mark.parametrize(
    ("module", "text"),
    [
        # Step 3.1: the round trip, in the SDK's own description of tools.
        (
            "anthropic.resources.messages.messages",
            "return the following back to the model in a subsequent `user`\n              message",
        ),
        ("anthropic.types.tool_param", "When true, guarantees schema validation on tool names and inputs"),
        ("anthropic.types.tool_choice_auto_param", "the model will output at most one tool\n    use."),
        # Step 3.2: arguments and call_id, strict and parallel tool calls.
        (
            "openai.types.responses.response_function_tool_call",
            "A JSON string of the arguments to pass to the function.",
        ),
        (
            "openai.types.responses.response_function_tool_call",
            "The unique ID of the function tool call generated by the model.",
        ),
        (
            "openai.types.responses.function_tool_param",
            "Whether strict parameter validation is enforced for this function tool.",
        ),
        ("openai.types.responses.response_create_params", "Whether to allow the model to run tool calls in parallel."),
        # Step 3.3: is_error.
        ("anthropic.types.tool_result_block_param", "the call ends\n    as `failed` if `is_error` is true"),
        # Step 3.4: what each tool_choice means.
        ("anthropic.types.tool_choice_auto_param", "The model will automatically decide whether to use tools."),
        ("anthropic.types.tool_choice_any_param", "The model will use any available tools."),
        ("anthropic.types.tool_choice_tool_param", "The model will use the specified tool with `tool_choice.name`."),
        ("anthropic.types.tool_choice_none_param", "The model will not be allowed to use tools."),
    ],
)
def test_the_sdks_own_source_says_what_module_3_quotes(module, text):
    assert text in inspect.getsource(importlib.import_module(module))


# Module 4: what the lessons state about streams, read from anthropic 2.25.0, openai 3.76.1 and fastapi 0.168.5.


def wire_events(events):
    return b"".join(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode() for name, data in events)


MESSAGE_START = {
    "type": "message_start",
    "message": {
        **ANTHROPIC_REPLY,
        "content": [],
        "stop_reason": None,
        "usage": {"input_tokens": 12, "output_tokens": 1},
    },
}
TEXT_EVENTS = [
    ("message_start", MESSAGE_START),
    ("ping", {"type": "ping"}),
    ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
    ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hi"}}),
]


def streaming_anthropic(body, sent, retries=2):
    def answer(request):
        sent.append(request)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    return anthropic.Anthropic(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=retries,
    )


def streaming_openai(stream, sent, retries=2):
    def answer(request):
        sent.append(request)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)

    return openai.OpenAI(
        api_key="test-key-not-real",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=retries,
    )


def test_the_anthropic_sdk_drops_ping_events_and_yields_six_kinds_of_event():
    ending = [
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 5}},
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    sent = []
    events = streaming_anthropic(wire_events(TEXT_EVENTS + ending), sent).messages.create(
        model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}], stream=True
    )
    assert [event.type for event in events] == [
        "message_start",
        "content_block_start",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    ]
    union = typing.get_args(typing.get_args(anthropic.types.RawMessageStreamEvent)[0])
    assert len(union) == 6


def test_an_error_event_makes_the_anthropic_sdk_raise_an_api_status_error_with_no_retry():
    error = ("error", {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
    sent = []
    events = streaming_anthropic(wire_events([*TEXT_EVENTS, error]), sent).messages.create(
        model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}], stream=True
    )
    seen = []
    with pytest.raises(anthropic.APIStatusError) as raised:
        for event in events:
            seen.append(event.type)
    assert seen == ["message_start", "content_block_start", "content_block_delta"]
    assert (raised.value.status_code, raised.value.body["error"]["type"], len(sent)) == (200, "overloaded_error", 1)


def test_the_openai_sdk_passes_an_error_event_on_without_raising():
    events = [
        (
            "response.created",
            {
                "type": "response.created",
                "sequence_number": 0,
                "response": {
                    **OPENAI_REPLY,
                    "status": "in_progress",
                    "parallel_tool_calls": True,
                    "tool_choice": "auto",
                    "tools": [],
                },
            },
        ),
        (
            "error",
            {"type": "error", "sequence_number": 1, "code": "server_error", "message": "Recorded.", "param": None},
        ),
    ]
    sent = []
    stream = httpx2.ByteStream(wire_events(events))
    got = list(streaming_openai(stream, sent).responses.create(model="m", input="Hi", stream=True))
    assert [event.type for event in got] == ["response.created", "error"]
    assert got[1].code == "server_error"


def test_a_responses_stream_that_breaks_raises_a_connection_error_and_is_not_sent_again():
    created = {
        "type": "response.created",
        "sequence_number": 0,
        "response": {
            **OPENAI_REPLY,
            "status": "in_progress",
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
        },
    }
    delta = {
        "type": "response.output_text.delta",
        "sequence_number": 1,
        "item_id": "msg_acme_test",
        "output_index": 0,
        "content_index": 0,
        "delta": "Hi",
        "logprobs": [],
    }

    class Breaks(httpx2.SyncByteStream):
        def __iter__(self):
            yield wire_events([("response.created", created), ("response.output_text.delta", delta)])
            raise httpx2.ReadError("connection lost")

    sent, seen = [], []
    with pytest.raises(openai.APIConnectionError):
        for event in streaming_openai(Breaks(), sent).responses.create(model="m", input="Hi", stream=True):
            seen.append(event.type)
    assert (seen, len(sent)) == (["response.created", "response.output_text.delta"], 1)


def test_async_with_on_an_async_stream_closes_the_connection():
    closed = []

    class Body(httpx2.AsyncByteStream):
        async def __aiter__(self):
            yield wire_events(TEXT_EVENTS)

        async def aclose(self):
            closed.append(True)

    async def run():
        transport = httpx2.MockTransport(
            lambda request: httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=Body())
        )
        client = anthropic.AsyncAnthropic(
            api_key="test-key-not-real", http_client=httpx2.AsyncClient(transport=transport), max_retries=0
        )
        stream = await client.messages.create(
            model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}], stream=True
        )
        async with stream:
            async for _ in stream:
                break
        return list(closed)

    assert asyncio.run(run()) == [True]


@pytest.mark.parametrize(
    ("module", "text"),
    [
        # Step 4.1: usage in message_delta is a running total, and a tool's input arrives as partial JSON.
        ("anthropic.types.message_delta_usage", "The cumulative number of output tokens which were used."),
        ("anthropic.lib.streaming._messages", "Usage counts on a message_delta are cumulative totals"),
        ("anthropic.types.message_delta_usage", "The cumulative number of input tokens read from the cache."),
        ("anthropic.lib.streaming._messages", "if event.usage.cache_read_input_tokens is not None:"),
        ("anthropic.types.input_json_delta", "partial_json: str"),
        ("anthropic._streaming", 'if sse.event == "ping":\n                    continue'),
        # Step 4.2: the lifecycle events of a Responses API stream.
        ("openai.types.responses.response_completed_event", "Emitted when the model response is complete."),
        ("openai.types.responses.response_incomplete_event", "emitted when a response finishes as incomplete"),
        ("openai.types.responses.response_failed_event", "An event that is emitted when a response fails."),
        ("openai.types.responses.response_text_delta_event", "Emitted when there is an additional text delta."),
        ("openai.types.responses.response_error_event", "Emitted when an error occurs."),
        # Step 4.3: FastAPI's own server-sent events response, which the step does not use.
        ("fastapi.sse", 'media_type = "text/event-stream"'),
        ("starlette.requests", "# If message isn't immediately available, move on"),
    ],
)
def test_the_sdks_own_source_says_what_module_4_quotes(module, text):
    assert text in inspect.getsource(importlib.import_module(module))


def test_the_sdks_own_reader_keeps_each_input_count_separately_across_message_delta():
    start = {
        **MESSAGE_START,
        "message": {
            **MESSAGE_START["message"],
            "usage": {"input_tokens": 12, "cache_read_input_tokens": 1800, "output_tokens": 1},
        },
    }
    events = [
        ("message_start", start),
        *TEXT_EVENTS[2:],
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"input_tokens": 12, "cache_read_input_tokens": 1800, "output_tokens": 14},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    sent = []
    client = streaming_anthropic(wire_events(events), sent)
    with client.messages.stream(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]) as stream:
        usage = stream.get_final_message().usage
    assert (usage.input_tokens, usage.cache_read_input_tokens, usage.output_tokens) == (12, 1800, 14)


def test_starlettes_streaming_response_leaves_its_body_open_when_a_send_fails():
    from starlette.responses import StreamingResponse

    closed = []

    async def body():
        try:
            yield b"one"
            yield b"two"
        finally:
            closed.append(True)

    async def run():
        async def receive():
            await asyncio.Event().wait()

        async def send(message):
            if message["type"] == "http.response.body" and message.get("body") == b"one":
                raise OSError("the connection is gone")

        response = StreamingResponse(body())
        with pytest.raises(OSError):
            await response({"type": "http", "asgi": {"version": "3.0"}}, receive, send)
        return list(closed)

    # Checked before anything else is awaited: the body is closed only later, when Python tidies up.
    assert asyncio.run(run()) == []


# Module 5: what the lessons state about retries, timeouts and the libraries Module 5 adds.


def error_reply(status, headers=None, sent=None, client="anthropic", retries=2):
    body = (
        {"type": "error", "error": {"type": "api_error", "message": "Recorded"}}
        if client == "anthropic"
        else {"error": {"message": "Recorded", "type": "server_error", "code": "server_error", "param": None}}
    )

    def answer(request):
        if sent is not None:
            sent.append(request)
        return httpx2.Response(status, headers=headers or {}, json=body)

    http_client = httpx2.Client(transport=httpx2.MockTransport(answer))
    if client == "anthropic":
        return anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=retries)
    return openai.OpenAI(api_key="test-key-not-real", http_client=http_client, max_retries=retries)


def call(client):
    if isinstance(client, anthropic.Anthropic):
        return client.messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    return client.responses.create(model="m", input="Hi")


def test_the_anthropic_sdk_waits_as_long_as_retry_after_says(monkeypatch):
    slept = []
    monkeypatch.setattr(anthropic._base_client.time, "sleep", slept.append)
    sent = []
    with pytest.raises(anthropic.RateLimitError):
        call(error_reply(429, {"retry-after": "120"}, sent))
    assert (len(sent), slept) == (3, [120.0, 120.0])


def test_the_anthropic_sdk_reads_retry_after_ms_before_retry_after(monkeypatch):
    slept = []
    monkeypatch.setattr(anthropic._base_client.time, "sleep", slept.append)
    with pytest.raises(anthropic.RateLimitError):
        call(error_reply(429, {"retry-after-ms": "1500", "retry-after": "9"}, retries=1))
    assert slept == [1.5]


def test_the_openai_sdk_does_not_retry_when_retry_after_is_longer_than_two_minutes():
    sent = []
    with pytest.raises(openai.RateLimitError):
        call(error_reply(429, {"retry-after": "300"}, sent, client="openai"))
    assert len(sent) == 1


@pytest.mark.parametrize("client", ["anthropic", "openai"])
def test_x_should_retry_false_stops_both_sdks_retrying_a_500(client):
    sent = []
    with pytest.raises((anthropic.InternalServerError, openai.InternalServerError)):
        call(error_reply(500, {"x-should-retry": "false"}, sent, client=client))
    assert len(sent) == 1


def test_x_should_retry_true_makes_the_anthropic_sdk_retry_even_a_400(monkeypatch):
    monkeypatch.setattr(anthropic._base_client.time, "sleep", lambda seconds: None)
    sent = []
    with pytest.raises(anthropic.BadRequestError):
        call(error_reply(400, {"x-should-retry": "true"}, sent))
    assert len(sent) == 3


def test_with_options_sets_the_timeout_and_retries_of_one_copy_and_the_request_carries_it():
    sent = []
    client = anthropic_client(sent)
    copy = client.with_options(timeout=httpx2.Timeout(20.0, connect=5.0), max_retries=1)
    copy.messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    client.messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}])
    assert sent[0].extensions["timeout"] == {"connect": 5.0, "read": 20.0, "write": 20.0, "pool": 20.0}
    assert sent[1].extensions["timeout"]["read"] == 600
    assert (copy.max_retries, client.max_retries) == (1, 0)


def test_a_read_timeout_becomes_an_api_timeout_error():
    def slow(request):
        raise httpx2.ReadTimeout("too slow", request=request)

    client = anthropic.Anthropic(
        api_key="test-key-not-real", http_client=httpx2.Client(transport=httpx2.MockTransport(slow)), max_retries=0
    )
    with pytest.raises(anthropic.APITimeoutError):
        call(client)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (403, anthropic.PermissionDeniedError),
        (404, anthropic.NotFoundError),
        (408, anthropic.RequestTimeoutError),
        (409, anthropic.ConflictError),
        (413, anthropic.ContentTooLargeError),
    ],
)
def test_more_statuses_have_their_own_anthropic_class(status, error):
    with pytest.raises(error):
        call(error_reply(status, retries=0))


def test_overloaded_is_a_kind_of_internal_server_error():
    assert issubclass(anthropic.OverloadedError, anthropic.InternalServerError)


def test_503_and_504_have_their_own_anthropic_classes_which_are_kinds_of_internal_server_error():
    for status, error in ((503, anthropic.ServiceUnavailableError), (504, anthropic.GatewayTimeoutError)):
        assert issubclass(error, anthropic.InternalServerError)
        with pytest.raises(error):
            call(error_reply(status, retries=0))
    with pytest.raises(anthropic.InternalServerError):
        call(error_reply(502, retries=0))


@pytest.mark.parametrize("client", ["anthropic", "openai"])
@pytest.mark.parametrize(
    ("status", "retried"),
    [(400, False), (401, False), (403, False), (404, False), (413, False), (408, True), (409, True), (429, True)]
    + [(status, True) for status in (500, 501, 502, 503, 504, 529, 599)],
)
def test_both_sdks_retry_408_409_429_and_every_status_of_500_or_more(client, status, retried, monkeypatch):
    monkeypatch.setattr(anthropic._base_client.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(openai._base_client.time, "sleep", lambda seconds: None)
    sent = []
    with pytest.raises((anthropic.APIStatusError, openai.APIStatusError)):
        call(error_reply(status, sent=sent, client=client))
    assert len(sent) == (3 if retried else 1)


@pytest.mark.parametrize("client", ["anthropic", "openai"])
def test_both_sdks_put_the_error_body_into_the_errors_message(client):
    # So str(error) can repeat whatever the provider's body holds, such as the request quoted back (step 5.6).
    quoted = "the text 'Ada Lovelock, room 214' is not allowed here"
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": quoted}}
    transport = httpx2.MockTransport(lambda request: httpx2.Response(400, json=body))
    http_client = httpx2.Client(transport=transport)
    sdk = anthropic.Anthropic if client == "anthropic" else openai.OpenAI
    with pytest.raises((anthropic.BadRequestError, openai.BadRequestError)) as raised:
        call(sdk(api_key="test-key-not-real", http_client=http_client, max_retries=0))
    assert "Ada Lovelock, room 214" in str(raised.value)


def test_pydantic_settings_reads_its_fields_from_prefixed_environment_variables(monkeypatch):
    from pydantic_settings import BaseSettings, SettingsConfigDict

    class Desk(BaseSettings):
        model_config = SettingsConfigDict(env_prefix="ACME_DESK_")
        fallback_model: str = "claude-haiku-5-5"

    monkeypatch.setenv("ACME_DESK_FALLBACK_MODEL", "gpt-6.2-sol")
    assert Desk().fallback_model == "gpt-6.2-sol"


def test_tenacity_reraise_gives_the_last_error_not_retry_error():
    from tenacity import RetryError, Retrying, stop_after_attempt

    calls = []

    def fails():
        calls.append(1)
        raise ValueError(len(calls))

    with pytest.raises(ValueError, match="3"):
        Retrying(stop=stop_after_attempt(3), sleep=lambda seconds: None, reraise=True)(fails)
    with pytest.raises(RetryError):
        Retrying(stop=stop_after_attempt(2), sleep=lambda seconds: None)(fails)


@pytest.mark.parametrize(
    ("module", "text"),
    [
        # Step 5.1: the SDKs' own retry timing.
        ("anthropic._constants", "INITIAL_RETRY_DELAY = 0.5"),
        ("anthropic._constants", "MAX_RETRY_DELAY = 8.0"),
        ("anthropic._base_client", "# If the API asks us to wait a certain amount of time, just do what it says."),
        ("openai._constants", "MAX_RETRY_AFTER_DELAY = 2 * 60"),
        # Step 5.2: the jitter formula in the waits.
        ("tenacity.wait", "The wait time is max(min, min(multiplier * 2**n + random.uniform(0, jitter), maximum))"),
        # Step 5.6: the log capture the tests use.
        ("structlog.testing", "Context manager that appends all logging statements to its yielded list"),
    ],
)
def test_the_sources_say_what_module_5_quotes(module, text):
    assert text in inspect.getsource(importlib.import_module(module))


def test_neither_sdk_reads_the_rate_limit_headers_so_their_names_are_settings():
    # Step 5.3 keeps the header names as settings because nothing in the pinned SDKs names them.
    import pathlib

    for sdk in (anthropic, openai):
        root = pathlib.Path(sdk.__file__).parent
        text = "".join(path.read_text(encoding="utf-8") for path in root.rglob("*.py"))
        assert "ratelimit-" not in text and "-ratelimit" not in text


class SlowBodyServer:
    """A server on this computer's loopback address that sends a reply's body in pieces, a pause apart. No network."""

    def __init__(self, pieces: int, pause: float):
        import http.server
        import threading
        import time

        body = json.dumps(ANTHROPIC_REPLY).encode()
        size = -(-len(body) // pieces)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["content-length"]))
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                for start in range(0, len(body), size):
                    self.wfile.write(body[start : start + size])
                    self.wfile.flush()
                    time.sleep(pause)

            def log_message(self, *args):
                pass

        class Quiet(http.server.ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                pass  # a client that gives up mid-reply breaks the connection; that is the point of the test

        self.server = Quiet(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_an_httpx2_timeout_limits_each_wait_not_the_whole_reply():
    # Step 5.4: six pieces 0.15 s apart take about 0.9 s in all, and a 0.5-second timeout lets the reply finish.
    import time

    server = SlowBodyServer(pieces=6, pause=0.15)
    try:
        client = anthropic.Anthropic(
            api_key="test-key-not-real", base_url=server.url, http_client=httpx2.Client(), max_retries=0
        )
        started = time.monotonic()
        client.with_options(timeout=0.5).messages.create(
            model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]
        )
        assert time.monotonic() - started > 0.5
    finally:
        server.close()


def test_asyncio_timeout_limits_the_whole_reply_from_the_async_client():
    import time

    server = SlowBodyServer(pieces=6, pause=0.15)

    async def run():
        client = anthropic.AsyncAnthropic(
            api_key="test-key-not-real", base_url=server.url, http_client=httpx2.AsyncClient(), max_retries=0
        )
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.4):
                await client.with_options(timeout=0.4).messages.create(
                    model="m", max_tokens=5, messages=[{"role": "user", "content": "Hi"}]
                )
        return time.monotonic() - started

    try:
        assert asyncio.run(run()) < 0.6
    finally:
        server.close()


# Module 6 and step 5.6's error codes: what the lessons state about counting, usage, caching and batches.


def test_the_anthropic_sdk_names_twelve_error_types():
    from anthropic.types.shared import ErrorType

    assert typing.get_args(ErrorType) == (
        "invalid_request_error",
        "authentication_error",
        "billing_error",
        "permission_error",
        "not_found_error",
        "rate_limit_error",
        "timeout_error",
        "api_error",
        "overloaded_error",
        "memory_precondition_failed_error",
        "memory_path_conflict_error",
        "conflict_error",
    )


def counting_client(sdk, body):
    sent = []

    def answer(request):
        sent.append(request)
        return httpx2.Response(200, json=body)

    http_client = httpx2.Client(transport=httpx2.MockTransport(answer))
    return sdk(api_key="test-key-not-real", http_client=http_client, max_retries=0), sent


def test_both_sdks_count_input_tokens_at_their_own_endpoints():
    claude, sent = counting_client(anthropic.Anthropic, {"input_tokens": 41})
    counted = claude.messages.count_tokens(model="m", messages=[{"role": "user", "content": "Hi"}])
    assert (type(counted).__name__, counted.input_tokens, sent[0].url.path) == (
        "MessageTokensCount",
        41,
        "/v1/messages/count_tokens",
    )
    gpt, sent = counting_client(openai.OpenAI, {"object": "response.input_tokens", "input_tokens": 38})
    counted = gpt.responses.input_tokens.count(model="m", input="Hi")
    assert (type(counted).__name__, counted.input_tokens, sent[0].url.path) == (
        "InputTokenCountResponse",
        38,
        "/v1/responses/input_tokens",
    )


def test_model_information_gives_the_input_window_which_can_be_missing():
    field = anthropic.types.ModelInfo.model_fields["max_input_tokens"]
    assert field.annotation == int | None and field.default is None


def test_openai_usage_says_what_was_read_from_and_written_to_the_cache():
    fields = openai.types.responses.response_usage.InputTokensDetails.model_fields
    assert {"cached_tokens", "cache_write_tokens"} <= set(fields)
    assert fields["cache_write_tokens"].is_required()


def test_a_cache_marker_lasts_five_minutes_or_an_hour():
    from anthropic.types import CacheControlEphemeralParam

    hints = typing.get_type_hints(CacheControlEphemeralParam, include_extras=True)
    assert typing.get_args(hints["ttl"]) == ("5m", "1h")
    assert typing.get_args(typing.get_args(hints["type"])[0]) == ("ephemeral",)


@pytest.mark.parametrize(
    ("module", "text"),
    [
        (
            "anthropic.resources.messages.messages",
            "Top-level cache control automatically applies a cache_control marker to the last\n"
            "              cacheable block in the request.",
        ),
        ("anthropic.types.text_block_param", "Create a cache control breakpoint at this content block."),
        (
            "openai.types.responses.response_create_params",
            "By default, OpenAI automatically chooses one implicit cache breakpoint.",
        ),
        ("openai.types.responses.response_create_params", "The `ttl` defaults to `30m`."),
        (
            "openai.types.responses.response_create_params",
            "Used by OpenAI to cache responses for similar requests to optimize your cache",
        ),
        ("anthropic.resources.messages.batches", "Batches\n        can take up to 24 hours to complete."),
        ("anthropic.types.messages.message_batch", "expire and end processing, which is 24 hours after creation."),
        (
            "anthropic.types.messages.message_batch",
            "Results in the file are not guaranteed to be in the same order as requests. Use\n"
            "    the `custom_id` field to match results to requests.",
        ),
        ("openai.types.batch_create_params", "Currently only `24h` is supported."),
        ("openai.types.batch_create_params", "must be uploaded with the purpose `batch`."),
    ],
)
def test_the_sdks_own_descriptions_say_what_module_6_quotes(module, text):
    assert text in inspect.getsource(importlib.import_module(module))


def test_cache_miss_reasons_name_what_changed_in_the_prefix():
    from anthropic.types import CacheMissReason

    names = {
        typing.get_args(member.model_fields["type"].annotation)[0]
        for member in typing.get_args(typing.get_args(CacheMissReason)[0])
    }
    assert {"system_changed", "tools_changed", "messages_changed", "model_changed"} <= names


def test_a_batch_result_is_one_of_four_kinds_and_a_batch_reply_can_say_it_was_batched():
    from anthropic.types.messages import MessageBatchResult

    kinds = {
        typing.get_args(member.model_fields["type"].annotation)[0]
        for member in typing.get_args(typing.get_args(MessageBatchResult)[0])
    }
    assert kinds == {"succeeded", "errored", "canceled", "expired"}
    statuses = typing.get_args(anthropic.types.messages.MessageBatch.model_fields["processing_status"].annotation)
    assert statuses == ("in_progress", "canceling", "ended")
    tier = anthropic.types.Usage.model_fields["service_tier"].annotation
    assert "batch" in typing.get_args(typing.get_args(tier)[0])


def test_an_openai_batch_runs_in_24_hours_on_the_responses_endpoint_from_a_batch_file():
    hints = typing.get_type_hints(openai.types.BatchCreateParams, include_extras=True)
    assert typing.get_args(typing.get_args(hints["completion_window"])[0]) == ("24h",)
    assert "/v1/responses" in typing.get_args(typing.get_args(hints["endpoint"])[0])
    assert "batch" in typing.get_args(openai.types.FilePurpose)


@pytest.mark.parametrize(
    ("field", "text"),
    [
        ("output_file_id", "The ID of the file containing the outputs of successfully executed requests."),
        ("error_file_id", "The ID of the file containing the outputs of requests with errors."),
    ],
)
def test_each_openai_batch_file_field_says_what_its_file_holds(field, text):
    # The description is the docstring right after the field, so each is checked against its own field.
    source = inspect.getsource(importlib.import_module("openai.types.batch"))
    assert f'    {field}: Optional[str] = None\n    """{text}"""' in source


# Module 7: what the lessons state about LiteLLM (1.113.7) and the Ollama client (0.6.5). LiteLLM keeps to its own
# price list when this is set, so importing it needs no network; step 7.3 sets it the same way.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


@pytest.fixture(scope="module")
def litellm():
    import litellm

    litellm.suppress_debug_info = True
    return litellm


def test_litellm_errors_are_kinds_of_the_openai_sdks_errors(litellm):
    for error in (
        litellm.RateLimitError,
        litellm.ServiceUnavailableError,
        litellm.InternalServerError,
        litellm.AuthenticationError,
        litellm.ContentPolicyViolationError,
        litellm.ContextWindowExceededError,
    ):
        assert issubclass(error, openai.APIStatusError), error
    assert issubclass(litellm.ContentPolicyViolationError, litellm.BadRequestError)
    assert issubclass(litellm.APIConnectionError, openai.APIConnectionError)


def test_litellm_builds_a_mock_reply_and_needs_a_prefix_for_a_model_it_does_not_know(litellm):
    messages = [{"role": "user", "content": "Hi"}]
    reply = litellm.completion(model="ollama/llama3.2", messages=messages, mock_response="Hello")
    assert (reply.choices[0].message.content, reply.choices[0].finish_reason) == ("Hello", "stop")
    with pytest.raises(litellm.BadRequestError, match="LLM Provider NOT provided"):
        litellm.completion(model="llama3.2", messages=messages, mock_response="Hello")
    with pytest.raises(litellm.RateLimitError):
        litellm.completion(
            model="anthropic/claude-haiku-5-5", messages=messages, mock_response="litellm.RateLimitError"
        )
    assert (
        litellm.responses(model="anthropic/claude-haiku-5-5", input="Hi", mock_response="Hello").output_text == "Hello"
    )


@pytest.mark.parametrize(
    ("module", "text"),
    [
        ("litellm.main", "Generate a mock completion response for testing or debugging purposes."),
        ("litellm.litellm_core_utils.get_model_cost_map", "at import on a background thread"),
        (
            "litellm.litellm_core_utils.get_model_cost_map",
            "``LITELLM_LOCAL_MODEL_COST_MAP=True`` or offline mode turns the remote map off.",
        ),
        ("ollama._client", "os.getenv('OLLAMA_API_KEY', None)"),
        ("ollama._client", "os.getenv('OLLAMA_HOST')"),
        ("ollama._client", "raise ConnectionError(CONNECTION_ERROR_MESSAGE) from None"),
    ],
)
def test_the_libraries_own_source_says_what_module_7_quotes(litellm, module, text):
    assert text in inspect.getsource(importlib.import_module(module))


def test_the_ollama_client_is_built_on_httpx_and_takes_a_json_schema_as_its_format():
    import httpx as classic
    import ollama

    client = ollama.Client(host="http://127.0.0.1:11434", transport=classic.MockTransport(lambda r: None))
    assert isinstance(client._client, classic.Client)
    assert "format" in inspect.signature(ollama.Client.chat).parameters


def test_litellms_catch_all_errors_have_no_status_class_and_some_of_its_exceptions_are_plain(litellm):
    for error in (litellm.exceptions.APIError, litellm.exceptions.APIResponseValidationError):
        assert issubclass(error, openai.APIError) and not issubclass(error, openai.APIStatusError), error
    for error in (
        litellm.exceptions.BudgetExceededError,
        litellm.exceptions.GuardrailRaisedException,
        litellm.exceptions.ModelNotMappedError,
    ):
        assert not issubclass(error, openai.OpenAIError), error


def test_the_ollama_client_maps_a_failed_connection_only_outside_a_stream():
    source = inspect.getsource(importlib.import_module("ollama._client"))
    assert "    except httpx.ConnectError:\n      raise ConnectionError(CONNECTION_ERROR_MESSAGE) from None" in source
    assert "          except httpx.HTTPStatusError as e:" in source  # the stream maps statuses, not connections


@pytest.mark.parametrize("stream", [False, True])
def test_the_ollama_client_raises_pydantics_validation_error_for_json_of_the_wrong_shape(stream):
    import httpx as classic
    import ollama

    # JSON that parses, with a `content` that is a number: the client's own ChatResponse refuses it.
    body = {"model": "llama3.2", "created_at": "2027-01-15T07:30:00Z", "message": {"role": "assistant", "content": 5}}

    def answer(request):
        if stream:
            return classic.Response(200, content=(json.dumps({**body, "done": False}) + "\n").encode())
        return classic.Response(200, json={**body, "done": True})

    client = ollama.Client(host="http://127.0.0.1:11434", transport=classic.MockTransport(answer))
    with pytest.raises(pydantic.ValidationError):
        result = client.chat(model="llama3.2", messages=[], stream=stream)
        if stream:
            list(result)
