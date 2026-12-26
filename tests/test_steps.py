"""The shape of every step: shared tests, starters that say "Not implemented", sizes, costs, and no secrets."""

import ast
import json
import re
from pathlib import Path

import anthropic
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXERCISES = ROOT / "course" / "exercises"
HANDS_ON = sorted(path.name for path in EXERCISES.iterdir() if (path / "problem" / "test_main.py").exists())
# Each file in a step stays under this size, so the workshop's editor and the engine's checks handle it.
MAX_FILE_BYTES = 100_000
# Text that looks like a real key: Anthropic keys start "sk-ant-", OpenAI keys "sk-" and then a long run of letters and
# digits. The tests' own placeholders ("test-key-not-real", "sk-ant-test-0000") are short on purpose.
KEY_PATTERN = re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}")


def course():
    return json.loads((ROOT / "course" / "course.json").read_text(encoding="utf-8"))


def listed_steps():
    return [step for module in course()["modules"] for exercise in module["exercises"] for step in exercise["steps"]]


def lab(step):
    return json.loads((EXERCISES / step / "lab.json").read_text(encoding="utf-8"))


def test_every_listed_step_that_is_not_a_recap_has_tests():
    recaps = [step for step in listed_steps() if lab(step).get("isRecap")]
    assert sorted(set(listed_steps()) - set(recaps)) == HANDS_ON


def test_each_module_owns_its_block_of_ids_and_ends_with_its_recap():
    for number, module in enumerate(course()["modules"]):
        steps = [step for exercise in module["exercises"] for step in exercise["steps"]]
        assert all(step[0] == str(number) for step in steps), module["title"]
        assert steps == sorted(steps) and steps[-1] == f"{number}9", module["title"]
        assert lab(steps[-1]).get("isRecap") is True


@pytest.mark.parametrize("step", HANDS_ON)
def test_problem_and_solution_share_their_tests_and_given_files(step):
    problem, solution = EXERCISES / step / "problem", EXERCISES / step / "solution"
    assert sorted(path.name for path in problem.iterdir() if path.is_file()) == sorted(
        path.name for path in solution.iterdir() if path.is_file()
    )
    for path in problem.iterdir():
        if path.is_file() and path.name != "main.py":
            assert path.read_bytes() == (solution / path.name).read_bytes(), f"{step}: {path.name}"


@pytest.mark.parametrize("step", HANDS_ON)
def test_every_starter_function_says_not_implemented(step):
    source = (EXERCISES / step / "problem" / "main.py").read_text(encoding="utf-8")
    names = re.findall(r'raise NotImplementedError\("Not implemented: (\w+)"\)', source)
    assert names
    for name in names:
        assert f"def {name}(" in source


def test_every_file_in_a_step_is_under_the_size_limit():
    for path in EXERCISES.rglob("*"):
        if path.is_file() and not any(part.startswith((".", "__")) for part in path.relative_to(EXERCISES).parts):
            assert path.stat().st_size < MAX_FILE_BYTES, path.relative_to(ROOT)


def test_no_file_holds_something_that_looks_like_a_real_key():
    for folder in ("course/exercises", "docs", "tests"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".md", ".ini", ".toml"}:
                assert not KEY_PATTERN.search(path.read_text(encoding="utf-8")), path.relative_to(ROOT)


CLIENTS = {"Anthropic", "AsyncAnthropic", "OpenAI", "AsyncOpenAI"}


def clients_that_can_find_real_credentials(source):
    """Each SDK client built without both an explicit api_key and an http_client: such a client looks for keys,
    tokens and saved profiles on the computer, and talks to the real provider."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            keywords = {keyword.arg for keyword in node.keywords}
            if name in CLIENTS and not {"api_key", "http_client"} <= keywords:
                found.append(f"{name} on line {node.lineno}")
    return found


def test_the_credential_check_finds_a_client_with_no_fake_key_or_transport():
    assert clients_that_can_find_real_credentials("import anthropic\nanthropic.Anthropic()") == ["Anthropic on line 2"]
    assert clients_that_can_find_real_credentials("OpenAI(api_key='test-key-not-real')") == ["OpenAI on line 1"]
    assert clients_that_can_find_real_credentials("AsyncAnthropic(api_key='k', http_client=fake)") == []


def test_a_step_that_can_reach_a_real_provider_says_it_can_cost_money():
    # A step whose code reads a provider's key, token or profile from the environment, or builds a client that can find
    # one itself, declares "paid-optional", so the workshop shows a notice. Step 0.1 only reports whether the two keys
    # are set, and never uses them.
    for step in HANDS_ON:
        for variant in ("problem", "solution"):
            for path in sorted((EXERCISES / step / variant).glob("*.py")):
                source = path.read_text(encoding="utf-8")
                reads_a_key = re.search(r"environ(?:\.get)?\(?\[?[\"'](?:ANTHROPIC|OPENAI)_[A-Z_]+", source)
                reaches_out = (reads_a_key and step != "01") or clients_that_can_find_real_credentials(source)
                if reaches_out:
                    cost = lab(step).get("cost")
                    kind = cost.get("kind") if isinstance(cost, dict) else cost
                    assert kind == "paid-optional", f"{step} {variant}/{path.name}: {reaches_out}"


@pytest.mark.parametrize(
    "step", [step for step in HANDS_ON if (EXERCISES / step / "problem" / "recorded.json").exists()]
)
def test_every_recorded_reply_has_the_shape_the_sdk_reads(step):
    recorded = json.loads((EXERCISES / step / "problem" / "recorded.json").read_text(encoding="utf-8"))
    for name, reply in recorded.items():
        if reply["status"] == 200:
            anthropic.types.Message.model_validate(reply["body"], strict=False)
            assert reply["body"]["id"].startswith("msg_acme_"), f"{step}: {name} uses a synthetic id"
        else:
            assert reply["body"]["type"] == "error" and reply["body"]["error"]["type"], f"{step}: {name}"
