"""Each lesson's tests catch the mistakes a learner is likely to make.

Every case copies a step's solution, plants one bug in its main.py, runs the step's own tests on the copy and expects
them to fail. A planted bug that the tests do not catch is a gap in the specification.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EXERCISES = Path(__file__).resolve().parents[1] / "course" / "exercises"

# (step, what the bug is, text in the solution's main.py, the text that replaces it)
PLANTED = [
    ("01", "versions compared as text", "if version < oldest:", "if text < str(oldest):"),
    (
        "01",
        "an unreadable version passes",
        "version = Version(text)\n",
        "version = Version(text) if text[:1].isdigit() else oldest\n",
    ),
    ("01", "a key of only spaces counts as set", 'if env.get(name, "").strip():', 'if env.get(name, ""):'),
    (
        "01",
        "the key's value is shown",
        'lines.append(f"{name}: set. Only',
        'lines.append(f"{name}: set ({env[name][-4:]}). Only',
    ),
    ("02", "stop_reason is not read", 'if message.stop_reason != "end_turn":', 'if message.stop_reason == "refusal":'),
    (
        "02",
        "the JSON is dug out of a code fence",
        "        data = json.loads(text)\n",
        '        data = json.loads(text.split("```json")[-1].split("```")[0])\n',
    ),
    (
        "02",
        "only the first text block is read",
        'for block in message.content if block.type == "text")',
        'for block in message.content[:1] if block.type == "text")',
    ),
    (
        "02",
        "the reply is validated in lax mode",
        "Triage.model_validate(data)",
        "Triage.model_validate(data, strict=False)",
    ),
    (
        "02",
        "only an overloaded service is caught",
        "except anthropic.APIStatusError",
        "except anthropic.OverloadedError",
    ),
    (
        "02",
        "a refused connection is not caught",
        "except anthropic.APIConnectionError:",
        "except anthropic.APITimeoutError:",
    ),
    (
        "02",
        "a field name the reply chose is copied into the reason",
        'else "an unknown field"',
        "else str(location[0])",
    ),
    (
        "02",
        "the guest's message is copied into the reason",
        '({type(error).__name__})")',
        '({type(error).__name__}): {text}")',
    ),
]


@pytest.mark.parametrize(("step", "bug", "old", "new"), PLANTED, ids=[f"{step}: {bug}" for step, bug, _, _ in PLANTED])
def test_the_steps_tests_catch_the_planted_bug(step, bug, old, new, tmp_path):
    copy = tmp_path / step
    shutil.copytree(EXERCISES / step / "solution", copy, ignore=shutil.ignore_patterns("__pycache__", ".*"))
    source = (copy / "main.py").read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the text to replace is not in the solution once: {old!r}"
    (copy / "main.py").write_text(source.replace(old, new), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=copy,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 1, f"{step}: the tests pass with the bug '{bug}':\n{result.stdout[-2000:]}"
