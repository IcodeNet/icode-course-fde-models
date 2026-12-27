"""Tests for step 7.3. Every LiteLLM call passes mock_response, so LiteLLM builds the reply itself: no network, no
key, no cost."""

import os

# Before LiteLLM is imported, as main.py does, so that importing it here fetches nothing from the internet.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm  # noqa: E402
import openai  # noqa: E402
import pytest  # noqa: E402

from main import (  # noqa: E402
    REPLY,
    SORTED,
    TEXT,
    DeskError,
    Draft,
    LiteLLMDesk,
    Triage,
    contract_failures,
    finished,
    litellm_errors,
    litellm_scenario,
    mock_error,
    model_id,
)


def desk(mock, provider: str = "anthropic", model: str = "claude-haiku-5-5") -> LiteLLMDesk:
    return LiteLLMDesk(provider, model, mock_response=mock)


# The model's name, with its provider in front.


@pytest.mark.parametrize(
    ("provider", "model", "named"),
    [("anthropic", "claude-haiku-5-5", "anthropic/claude-haiku-5-5"), ("ollama", "llama3.2", "ollama/llama3.2")],
)
def test_the_model_is_named_with_its_provider_in_front(provider, model, named):
    assert model_id(provider, model) == named


def test_the_prefix_is_what_tells_litellm_which_provider_to_call():
    # A model LiteLLM does not know by name alone needs its provider in front: without it, LiteLLM refuses.
    assert desk(REPLY, "ollama", "llama3.2").draft(TEXT) == Draft(REPLY, "ollama", "llama3.2")
    with pytest.raises(litellm.BadRequestError, match="LLM Provider NOT provided"):
        litellm.completion(model="llama3.2", messages=[{"role": "user", "content": TEXT}], mock_response=REPLY)


# The hotel's types out, whatever LiteLLM returns.


def test_a_draft_is_our_draft_of_plain_text():
    draft = desk(REPLY).draft(TEXT)
    assert type(draft) is Draft and type(draft.text) is str and draft == Draft(REPLY, "anthropic", "claude-haiku-5-5")


def test_a_triage_is_read_into_our_triage():
    triage = desk('{"intent": "parking", "urgent": true, "room_number": null}').triage(TEXT)
    assert type(triage) is Triage and triage == SORTED


def test_a_triage_that_does_not_fit_is_a_bad_reply():
    with pytest.raises(DeskError) as raised:
        desk('{"intent": "car park", "urgent": "yes"}').triage(TEXT)
    assert raised.value.kind == "bad_reply"


@pytest.mark.parametrize(("finish_reason", "kind"), [("length", "bad_reply"), ("content_filter", "refused")])
def test_how_a_reply_finished_is_read_before_its_text(finish_reason, kind):
    for method in ("draft", "triage"):
        with pytest.raises(DeskError) as raised:
            getattr(desk(finished('{"intent": "parking"', finish_reason)), method)(TEXT)
        assert raised.value.kind == kind


# LiteLLM's errors are OpenAI-shaped, whichever provider failed; they become ours.


@pytest.mark.parametrize(
    ("mock", "kind"),
    [
        (mock_error(litellm.ServiceUnavailableError), "unavailable"),
        ("litellm.RateLimitError", "unavailable"),
        ("litellm.InternalServerError", "unavailable"),
        (mock_error(litellm.AuthenticationError), "rejected"),
        (mock_error(litellm.ContentPolicyViolationError), "refused"),
        ("litellm.ContextWindowExceededError", "rejected"),
    ],
)
def test_litellm_errors_become_our_error(mock, kind):
    for method in ("draft", "triage"):
        with pytest.raises(DeskError) as raised:
            getattr(desk(mock), method)(TEXT)
        assert raised.value.kind == kind and not isinstance(raised.value, openai.APIError)


def test_an_anthropic_error_through_litellm_is_an_openai_error_until_the_adapter_maps_it():
    error = mock_error(litellm.ServiceUnavailableError)
    assert isinstance(error, openai.APIStatusError) and error.status_code == 503  # type: ignore[attr-defined]


def test_the_mapping_works_on_its_own_and_keeps_the_cause():
    with pytest.raises(DeskError) as raised, litellm_errors("anthropic"):
        raise mock_error(litellm.RateLimitError)
    assert raised.value.kind == "unavailable" and isinstance(raised.value.__cause__, litellm.RateLimitError)


# The same contract as step 7.2.


def test_litellm_keeps_every_rule_of_the_contract():
    assert contract_failures(litellm_scenario) == []


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (litellm.exceptions.APIError(status_code=500, message="m", llm_provider="anthropic", model="m"), "unavailable"),
        (litellm.exceptions.APIError(status_code=400, message="m", llm_provider="anthropic", model="m"), "rejected"),
        (
            litellm.exceptions.APIResponseValidationError(message="m", llm_provider="anthropic", model="m"),
            "unavailable",
        ),
        (litellm.exceptions.APIConnectionError(message="m", llm_provider="anthropic", model="m"), "unavailable"),
        (litellm.exceptions.Timeout(message="m", llm_provider="anthropic", model="m"), "unavailable"),
    ],
)
def test_litellms_catch_all_connection_and_timeout_errors_become_ours(error, kind):
    for method in ("draft", "triage"):
        try:
            getattr(desk(error), method)(TEXT)
        except Exception as raised_error:
            raised = raised_error
        else:
            pytest.fail("no error raised")
        assert isinstance(raised, DeskError), f"{type(raised).__name__} left the adapter"
        assert raised.kind == kind


def test_the_triage_sends_its_schema_and_both_methods_limit_the_reply(monkeypatch):
    import main

    calls = []
    real = litellm.completion

    def recording(**kwargs):
        calls.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(main.litellm, "completion", recording)
    desk('{"intent": "parking", "urgent": true, "room_number": null}').triage(TEXT)
    desk(REPLY).draft(TEXT)
    assert calls[0].get("response_format") is Triage
    assert [call.get("max_tokens") for call in calls] == [main.MAX_TOKENS, main.MAX_TOKENS]


def test_a_stream_chunk_with_no_choice_is_skipped(monkeypatch):
    import main

    class Chunk:
        def __init__(self, choices):
            self.choices = choices

    class Delta:
        content = "Hello"

    class Choice:
        delta = Delta()
        finish_reason = "stop"

    monkeypatch.setattr(main.litellm, "completion", lambda **kwargs: iter([Chunk([]), Chunk([Choice()])]))
    try:
        pieces = list(desk(REPLY).stream(TEXT))
    except IndexError:
        pytest.fail("a chunk with no choice broke the stream")
    assert pieces == ["Hello"]


def test_an_openai_error_with_no_status_is_unavailable():
    import httpx2

    error = openai.APIError("no status", httpx2.Request("POST", "https://example.invalid/v1/chat"), body=None)
    assert not hasattr(error, "status_code")
    with pytest.raises(DeskError) as raised, litellm_errors("anthropic"):
        raise error
    assert raised.value.kind == "unavailable" and raised.value.__cause__ is error
