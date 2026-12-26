"""Tests for step 0.1. They read version numbers and environment variables only: no network, no API key."""

import pytest
from packaging.version import Version

from main import KEYS, NEEDED, installed_versions, key_report, readiness

READY = {name: str(version) for name, version in NEEDED.items()}

# readiness: compare the installed packages with NEEDED.


def test_the_pinned_versions_are_ready():
    assert readiness(READY) == []


def test_a_newer_version_is_ready():
    assert readiness({**READY, "anthropic": "2.30.1"}) == []


def test_a_missing_package_says_to_run_setup():
    found = {name: text for name, text in READY.items() if name != "openai"}
    assert readiness(found) == ["openai is not installed. Run `npm run setup`."]


def test_a_version_of_none_is_not_installed():
    assert readiness({**READY, "httpx2": None}) == ["httpx2 is not installed. Run `npm run setup`."]


def test_an_older_version_says_which_and_what_is_needed():
    assert readiness({**READY, "anthropic": "1.17.0"}) == [
        "anthropic 1.17.0 is older than 2.25.0. Run `npm run setup`."
    ]


def test_versions_compare_as_numbers_not_as_text():
    # As text, "2.9.0" sorts after "2.25.0", because 9 comes after 2. As a version it is older.
    assert "2.9.0" > "2.25.0"
    assert readiness({**READY, "anthropic": "2.9.0"}) == ["anthropic 2.9.0 is older than 2.25.0. Run `npm run setup`."]


def test_a_pre_release_of_the_needed_version_is_older():
    assert readiness({**READY, "openai": "3.76.1rc1"}) == [
        "openai 3.76.1rc1 is older than 3.76.1. Run `npm run setup`."
    ]


def test_a_version_that_cannot_be_read_says_so():
    assert readiness({**READY, "pydantic": "unknown"}) == [
        "pydantic reports a version that cannot be read: unknown. Run `npm run setup`."
    ]


def test_every_problem_is_listed_in_the_order_of_needed():
    found = {"anthropic": "1.0.0", "openai": None, "httpx2": "2.18.2", "pydantic": "two"}
    assert readiness(found) == [
        "anthropic 1.0.0 is older than 2.25.0. Run `npm run setup`.",
        "openai is not installed. Run `npm run setup`.",
        "pydantic reports a version that cannot be read: two. Run `npm run setup`.",
    ]


def test_readiness_uses_the_needed_it_is_given():
    assert readiness({"ollama": "0.6.5"}, needed={"ollama": Version("0.7.0")}) == [
        "ollama 0.6.5 is older than 0.7.0. Run `npm run setup`."
    ]


# key_report: whether each key is set, never its value.

NOT_SET = "not set. The course does not need it."
SET = "set. Only steps marked paid-optional can use it, and only when you choose."


def test_no_keys_is_the_normal_case():
    assert key_report({}) == [f"{name}: {NOT_SET}" for name in KEYS]


def test_a_set_key_is_reported_as_set():
    assert key_report({"ANTHROPIC_API_KEY": "sk-ant-test-0000"}) == [
        f"ANTHROPIC_API_KEY: {SET}",
        f"OPENAI_API_KEY: {NOT_SET}",
    ]


def test_a_key_of_only_spaces_is_not_set():
    assert key_report({"OPENAI_API_KEY": "   "}) == [f"{name}: {NOT_SET}" for name in KEYS]


@pytest.mark.parametrize("value", ["sk-ant-test-0000", "sk-test-1234", "acme-test-key-7f3a"])
def test_the_value_of_a_key_never_appears(value):
    lines = key_report({"ANTHROPIC_API_KEY": value, "OPENAI_API_KEY": value})
    assert all(value not in line for line in lines)


def test_key_report_uses_the_names_it_is_given():
    assert key_report({"ACME_KEY": "x"}, keys=("ACME_KEY",)) == [f"ACME_KEY: {SET}"]


# This computer: the real packages in course/.venv.


def test_this_computer_is_ready():
    problems = readiness(installed_versions())
    assert problems == [], "\n".join(problems)
