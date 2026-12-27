"""Tests for step 8.8. They read the pack, the price list, the regression set, the handover note and the CI workflow
in this folder: no model, no network, no key."""

import re
from decimal import Decimal
from pathlib import Path

import pytest

from main import (
    NOTE,
    PACK_FILE,
    SECTIONS,
    Limits,
    check,
    load_prices,
    note_problems,
    preflight,
    setting_lines,
)

HERE = Path(__file__).resolve().parent
# In your own repository the workflow lives in .github/workflows/; here it sits beside the code.
WORKFLOW = HERE / "ci.yml" if (HERE / "ci.yml").exists() else HERE / ".github" / "workflows" / "ci.yml"
PRICES = load_prices()


# The pre-flight check.


def test_the_defaults_the_pack_the_prices_and_the_set_are_ready():
    assert preflight(Limits(), PRICES) == []


def test_a_broken_pack_says_what_is_wrong(tmp_path):
    broken = tmp_path / "pack.md"
    broken.write_text(PACK_FILE.read_text(encoding="utf-8").replace("## POOL-01", "## pool-1"), encoding="utf-8")
    assert preflight(Limits(), PRICES, pack=broken) == [
        "the pack does not load: passage id 'pool-1' is not capital letters, a hyphen and two digits"
    ]


def test_a_model_with_no_price_is_named_for_the_primary_and_the_fallback():
    limits = Limits(model="claude-mystery-1", fallback_model="gpt-mystery-1")
    assert preflight(limits, PRICES) == ["no price for anthropic/claude-mystery-1", "no price for openai/gpt-mystery-1"]
    assert preflight(Limits(fallback_provider=None, fallback_model="gpt-mystery-1"), PRICES) == []


def test_settings_that_cannot_work_are_named_in_order():
    limits = Limits(
        fallback_provider="anthropic",
        fallback_model="claude-haiku-5-5",
        deadline_seconds=1.0,
        max_tokens=50,
        budget_per_guest_per_day=Decimal("0.001"),
    )
    assert preflight(limits, PRICES) == [
        "the fallback is the same as the primary",
        "the deadline leaves no time for a call",
        "max_tokens is below least_tokens",
        "the budgets are not in order: per call, per guest per day, per day",
    ]


def test_the_regression_set_must_load_and_be_the_release_bar(tmp_path):
    small = tmp_path / "cases.jsonl"
    small.write_text('{"id": "D01"}\n{"id": "D02"}\n', encoding="utf-8")
    assert preflight(Limits(), PRICES, cases=small) == ["the regression set holds 2 cases, fewer than 100"]
    small.write_text('{"id": "D01"}\nnot a case\n', encoding="utf-8")
    assert preflight(Limits(), PRICES, cases=small) == ["the regression set does not load: line 2 is not a case"]


def test_the_check_command_reads_the_settings_and_gives_the_exit_code(monkeypatch, capsys):
    assert check() == 0 and capsys.readouterr().out == "ready to start\n"
    monkeypatch.setenv("ACME_DESK_MAX_TOKENS", "50")
    assert check() == 1 and capsys.readouterr().out == "problem: max_tokens is below least_tokens\n"


# The handover note, against the code.


NOTE_TEXT = NOTE.read_text(encoding="utf-8")


def test_the_note_is_in_step_with_the_settings():
    assert note_problems(NOTE_TEXT) == []


def test_a_default_that_changed_in_the_code_but_not_in_the_note_is_reported():
    old = NOTE_TEXT.replace("| `ACME_DESK_DEADLINE_SECONDS` | `8.0` |", "| `ACME_DESK_DEADLINE_SECONDS` | `10.0` |")
    assert note_problems(old) == ["ACME_DESK_DEADLINE_SECONDS: the note says 10.0, the code says 8.0"]


def test_a_setting_missing_from_the_note_and_one_the_code_no_longer_has_are_reported():
    row = next(line for line in NOTE_TEXT.splitlines() if "`ACME_DESK_CACHE_KEY`" in line)
    stale = NOTE_TEXT.replace(row, "| `ACME_DESK_RETRIES` | `2` | How often a call is tried again. |")
    assert note_problems(stale) == [
        "ACME_DESK_CACHE_KEY is not in the note",
        "ACME_DESK_RETRIES is in the note but not in the settings",
    ]


def test_the_sections_must_be_the_five_in_order():
    renamed = NOTE_TEXT.replace("## Run it", "## Start it")
    assert note_problems(renamed) == [f"the sections are not {', '.join(SECTIONS)}"]


def test_the_five_sections_in_another_order_are_reported():
    # The same five headings, with "Operate it" and "Known limits" swapped: the set is right, the order is not.
    swapped = NOTE_TEXT.replace("## Operate it", "## @").replace("## Known limits", "## Operate it")
    swapped = swapped.replace("## @", "## Known limits")
    assert note_problems(swapped) == [f"the sections are not {', '.join(SECTIONS)}"]


def test_a_section_heading_used_twice_is_reported():
    twice = NOTE_TEXT + "\n## Known limits\n\n- One more limit.\n"
    assert note_problems(twice) == [f"the sections are not {', '.join(SECTIONS)}"]


def test_a_setting_with_two_rows_is_reported_even_when_the_last_is_right():
    row = "| `ACME_DESK_DEADLINE_SECONDS` | `8.0` |"
    twice = NOTE_TEXT.replace(row, "| `ACME_DESK_DEADLINE_SECONDS` | `10.0` | A second row. |\n" + row)
    assert note_problems(twice) == ["ACME_DESK_DEADLINE_SECONDS is in the note more than once"]


def test_every_setting_has_a_row_and_none_is_left_out():
    assert len(setting_lines()) == len(Limits.model_fields) == 14


def test_the_note_holds_no_key():
    assert not re.search(r"sk-[A-Za-z0-9_-]{8,}|API_KEY\s*=\s*\S", NOTE_TEXT)


# The CI workflow (given), as GitHub reads it.


WORKFLOW_TEXT = WORKFLOW.read_text(encoding="utf-8")


def test_the_workflow_runs_on_every_push_and_pull_request_with_read_only_access_and_a_time_limit():
    assert re.search(r"^on:\n  push:\n  pull_request:", WORKFLOW_TEXT, re.MULTILINE)
    assert re.search(r"^permissions:\n  contents: read$", WORKFLOW_TEXT, re.MULTILINE)
    assert re.search(r"timeout-minutes: \d+", WORKFLOW_TEXT)


def test_the_actions_are_pinned_to_commits():
    pins = re.findall(r"uses: ([\w-]+/[\w-]+)@(\S+)", WORKFLOW_TEXT)
    assert {name for name, _ in pins} == {"actions/checkout", "astral-sh/setup-uv"}
    assert all(re.fullmatch(r"[0-9a-f]{40}", pin) for _, pin in pins)


@pytest.mark.parametrize(
    "command",
    [
        "uv sync --locked",
        "uv run ruff check",
        "uv run ruff format --check",
        "uv run mypy --strict main.py",
        "uv run python main.py check",
        "uv run pytest",
    ],
)
def test_the_workflow_runs_each_check(command):
    assert re.search(rf"(run: |^\s+){re.escape(command)}", WORKFLOW_TEXT, re.MULTILINE)


def test_the_workflow_needs_no_key():
    assert "secrets." not in WORKFLOW_TEXT and "API_KEY" not in WORKFLOW_TEXT
