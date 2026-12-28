"""Tests for step 5.5. The models are played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import openai
import pytest

from main import (
    Answer,
    DeadlineExceeded,
    ForAPerson,
    Settings,
    answer,
    anthropic_asker,
    falls_back,
    openai_asker,
)

TEXT = "Hello, what time is breakfast on Sunday?"
SETTINGS = ("PRIMARY_PROVIDER", "PRIMARY_MODEL", "FALLBACK_PROVIDER", "FALLBACK_MODEL")


@pytest.fixture(autouse=True)
def no_settings_from_this_computer(monkeypatch):
    """Each test starts from the defaults, whatever ACME_DESK_ variables this computer has set."""
    for name in SETTINGS:
        monkeypatch.delenv(f"ACME_DESK_{name}", raising=False)


@pytest.fixture
def to_openai() -> Settings:
    return Settings(fallback_provider="openai", fallback_model="gpt-6.2-sol")


def models_asked(sent) -> list[str]:
    return [json.loads(request.content)["model"] for request in sent]


def test_the_primary_answers_and_the_answer_says_who_wrote_it():
    first, sent = anthropic_asker("answered")
    result = answer(Settings(), {"anthropic": first}, TEXT)
    assert result == Answer("Hello Guest, breakfast on Sunday starts at 7:30.", "anthropic", "claude-sonnet-5-6")
    assert models_asked(sent) == ["claude-sonnet-5-6"]


def test_an_overloaded_primary_falls_back_to_the_smaller_model_set_in_the_settings():
    first, sent = anthropic_asker("overloaded", "answered_by_haiku")
    result = answer(Settings(), {"anthropic": first}, TEXT)
    assert result == Answer("Hello Guest, breakfast on Sunday is from 7:30.", "anthropic", "claude-haiku-5-5")
    assert models_asked(sent) == ["claude-sonnet-5-6", "claude-haiku-5-5"]


def test_an_overloaded_primary_falls_back_to_the_other_provider_when_the_settings_say_so(to_openai):
    first, sent = anthropic_asker("overloaded")
    other, other_sent = openai_asker("openai_answered")
    result = answer(to_openai, {"anthropic": first, "openai": other}, TEXT)
    assert result == Answer(
        "Hello Guest, breakfast on Sunday starts at 7:30 in the river room.", "openai", "gpt-6.2-sol"
    )
    assert (len(sent), models_asked(other_sent)) == (1, ["gpt-6.2-sol"])


def test_a_deadline_that_ran_out_does_not_fall_back_because_no_time_is_left_for_it(to_openai):
    def too_slow(model: str, text: str) -> str:
        raise DeadlineExceeded("too little time left for another attempt")

    other, other_sent = openai_asker("openai_answered")
    assert answer(to_openai, {"anthropic": too_slow, "openai": other}, TEXT) == ForAPerson(
        "the model could not answer (DeadlineExceeded)"
    )
    assert other_sent == []


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("bad_request", "BadRequestError"),
        ("unauthorized", "AuthenticationError"),
        ("rate_limited", "RateLimitError"),
        ("server_error", "InternalServerError"),
    ],
)
def test_an_error_that_is_not_an_overload_never_asks_the_fallback(name, error, to_openai):
    first, _ = anthropic_asker(name)
    other, other_sent = openai_asker("openai_answered")
    assert answer(to_openai, {"anthropic": first, "openai": other}, TEXT) == ForAPerson(
        f"the model could not answer ({error})"
    )
    assert other_sent == []


def test_a_fallback_that_fails_too_goes_to_a_person(to_openai):
    first, _ = anthropic_asker("overloaded")
    other, _ = openai_asker("openai_server_error")
    assert answer(to_openai, {"anthropic": first, "openai": other}, TEXT) == ForAPerson(
        "neither model could answer (InternalServerError)"
    )


def test_the_fallback_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("ACME_DESK_FALLBACK_PROVIDER", "openai")
    monkeypatch.setenv("ACME_DESK_FALLBACK_MODEL", "gpt-6.2-sol")
    first, _ = anthropic_asker("overloaded")
    other, _ = openai_asker("openai_answered")
    assert answer(Settings(), {"anthropic": first, "openai": other}, TEXT).model == "gpt-6.2-sol"  # type: ignore[union-attr]


def test_the_primary_can_be_the_other_provider_too():
    other, _ = openai_asker("openai_answered")
    settings = Settings(primary_provider="openai", primary_model="gpt-6.2-sol")
    assert answer(settings, {"openai": other}, TEXT).provider == "openai"  # type: ignore[union-attr]


# falls_back on its own.


def error_of(name: str) -> BaseException:
    ask, _ = anthropic_asker(name)
    try:
        ask("claude-haiku-5-5", TEXT)
    except Exception as error:
        return error
    raise AssertionError("no error")


def test_falls_back_only_for_an_overload():
    assert falls_back(error_of("overloaded"))
    assert not falls_back(DeadlineExceeded("late"))
    for name in ("bad_request", "unauthorized", "rate_limited", "server_error"):
        assert not falls_back(error_of(name)), name
    assert not falls_back(ValueError("no"))
    assert isinstance(error_of("overloaded"), anthropic.OverloadedError)
    assert type(error_of("server_error")) is anthropic.InternalServerError
    assert issubclass(anthropic.OverloadedError, anthropic.InternalServerError)
    assert not issubclass(openai.InternalServerError, anthropic.APIError)
