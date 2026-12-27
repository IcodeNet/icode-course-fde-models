"""The shape of every step: shared tests, starters that say "Not implemented", sizes, costs, and no secrets."""

import ast
import json
import re
from pathlib import Path

import anthropic
import ollama
import openai
import pydantic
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
        assert re.search(rf"def {name}[\[(]", source), name  # a generic function has [T] before its arguments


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
# Keyword arguments that make a client, or a copy of one made with `with_options`, find or use a credential of its own,
# or reach the network: a saved profile or config, a token, a credentials provider, an admin key, or a new HTTP client.
REACHING_KEYWORDS = {"auth_token", "credentials", "config", "profile", "admin_api_key", "http_client", "api_key"}
# Every credential the pinned SDKs read from the environment (anthropic 2.25.0's `_client.py` and
# `lib/credentials/_constants.py`, openai 3.76.1's `lib/_client_auth.py`), and the files of a saved Anthropic profile.
# An explicit key stops the look-up for another key, token or profile, but the SDKs still read the base URL, custom
# headers (which can carry a credential that replaces the key), webhook secrets and OpenAI's organisation and project.
CREDENTIAL_NAMES = {
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_PROFILE",
    "ANTHROPIC_CONFIG_DIR",
    "ANTHROPIC_IDENTITY_TOKEN",
    "ANTHROPIC_IDENTITY_TOKEN_FILE",
    "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_CUSTOM_HEADERS",
    "ANTHROPIC_WEBHOOK_SIGNING_KEY",
    "OPENAI_API_KEY",
    "OPENAI_ADMIN_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_CUSTOM_HEADERS",
    "OPENAI_ORG_ID",
    "OPENAI_PROJECT_ID",
    "OPENAI_WEBHOOK_SECRET",
}
PROFILE_FILES = ("active_config", ".config/anthropic")


def call_name(node):
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)


def is_none(node):
    return isinstance(node, ast.Constant) and node.value is None


def clients_that_can_find_real_credentials(source):
    """Each SDK client that can look for keys, tokens and saved profiles on the computer, or talk to the real provider:
    one built without both an explicit api_key and an http_client, with either of them set to None, with `**` keyword
    arguments that the check cannot read, or with a credential of its own (a token, a profile, a config, a credentials
    provider or an admin key); and each `with_options` or `copy` call that swaps the key, a credential or the HTTP
    client, or passes `**` keyword arguments."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node)
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        if name in CLIENTS:
            if (
                not {"api_key", "http_client"} <= set(keywords)
                or None in keywords
                or any(is_none(keywords[key]) for key in ("api_key", "http_client"))
                or set(keywords) & (REACHING_KEYWORDS - {"api_key", "http_client"})
            ):
                found.append(f"{name} on line {node.lineno}")
        elif name in {"with_options", "copy"} and (None in keywords or set(keywords) & REACHING_KEYWORDS):
            found.append(f"{name} on line {node.lineno}")
    return found


def reads_credentials(source):
    """Each place in the code that names a credential the SDKs read, or a saved profile's files. A docstring that only
    mentions one does not count."""
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if node.value in CREDENTIAL_NAMES or any(part in node.value for part in PROFILE_FILES):
                found.append(f"{node.value!r} on line {node.lineno}")
    return found


def test_the_credential_check_finds_a_client_with_no_fake_key_or_transport():
    assert clients_that_can_find_real_credentials("import anthropic\nanthropic.Anthropic()") == ["Anthropic on line 2"]
    assert clients_that_can_find_real_credentials("OpenAI(api_key='test-key-not-real')") == ["OpenAI on line 1"]
    assert clients_that_can_find_real_credentials("AsyncAnthropic(api_key='k', http_client=fake)") == []


@pytest.mark.parametrize(
    "source",
    [
        "Anthropic(**options)",
        "Anthropic(api_key='k', http_client=fake, **options)",
        "OpenAI(api_key='k', http_client=None)",
        "Anthropic(api_key=None, http_client=fake)",
        "Anthropic(api_key='k', http_client=fake, profile='front-desk')",
        "Anthropic(api_key='k', http_client=fake, auth_token='t')",
        "OpenAI(api_key='k', http_client=fake, admin_api_key='a')",
        "client.with_options(http_client=real)",
        "client.with_options(api_key=key)",
        "client.with_options(**options)",
        "client.copy(http_client=None)",
    ],
)
def test_the_credential_check_finds_every_way_round_it(source):
    assert clients_that_can_find_real_credentials(source) != []


def test_the_credential_check_lets_a_copy_with_other_settings_through():
    assert clients_that_can_find_real_credentials("client.with_options(max_retries=0, timeout=5)") == []


def test_the_credential_reader_check_finds_every_name_and_ignores_docstrings():
    assert reads_credentials('def f():\n    """Reads ANTHROPIC_PROFILE."""\n    return 1') == []
    for name in sorted(CREDENTIAL_NAMES):
        assert reads_credentials(f"os.environ.get({name!r})") == [f"{name!r} on line 1"]
    assert reads_credentials("Path.home() / '.config/anthropic'") != []
    assert reads_credentials("folder / 'active_config'") != []


def test_the_credential_reader_check_tells_a_docstring_from_a_read_that_follows_it():
    assert reads_credentials('"""Reads .config/anthropic."""\n') == []
    source = 'def f():\n    """Reads the key."""\n    return os.environ.get("OPENAI_API_KEY")\n'
    assert reads_credentials(source) == ["'OPENAI_API_KEY' on line 3"]


def test_a_step_that_can_reach_a_real_provider_says_it_can_cost_money():
    # A step whose code names a credential the SDKs read, or a saved profile's files, or builds a client that can find
    # one itself, declares "paid-optional", so the workshop shows a notice. Step 0.1 only reports whether the two keys
    # are set, and never uses them.
    for step in HANDS_ON:
        for variant in ("problem", "solution"):
            for path in sorted((EXERCISES / step / variant).glob("*.py")):
                source = path.read_text(encoding="utf-8")
                reaches_out = (
                    reads_credentials(source) if step != "01" else []
                ) + clients_that_can_find_real_credentials(source)
                if reaches_out:
                    cost = lab(step).get("cost")
                    kind = cost.get("kind") if isinstance(cost, dict) else cost
                    assert kind == "paid-optional", f"{step} {variant}/{path.name}: {reaches_out}"


def test_only_a_step_marked_paid_optional_can_reach_a_provider():
    # The other side of the rule: a step marked paid-optional really has a live path, so the notice is not noise.
    for step in HANDS_ON:
        cost = lab(step).get("cost")
        if isinstance(cost, dict) and cost.get("kind") == "paid-optional":
            source = (EXERCISES / step / "solution" / "main.py").read_text(encoding="utf-8")
            assert reads_credentials(source) or clients_that_can_find_real_credentials(source), step


ANTHROPIC_EVENT = pydantic.TypeAdapter(anthropic.types.RawMessageStreamEvent)
OPENAI_EVENT = pydantic.TypeAdapter(openai.types.responses.ResponseStreamEvent)


def check_stream(step, name, reply):
    """A recorded stream: each event in the shape its SDK reads, with synthetic ids and no credential in its headers.

    A `ping` and an Anthropic `error` event are what the API writes on the wire; the Anthropic SDK drops the first and
    raises on the second, so they are checked by hand. `breaks_after`, when given, is how many events reach the client
    before the connection is lost.
    """
    assert reply["status"] == 200 and reply["headers"]["content-type"] == "text/event-stream", f"{step}: {name}"
    assert not {"authorization", "x-api-key"} & {key.lower() for key in reply["headers"]}
    for header in ("request-id", "x-request-id"):
        if header in reply["headers"]:
            assert reply["headers"][header].startswith("req_acme_"), f"{step}: {name} {header}"
    for event in reply["events"]:
        data = event["data"]
        assert event["event"] == data["type"], f"{step}: {name} names its event twice, differently"
        if data["type"] == "ping":
            continue
        if data["type"] == "error" and "error" in data:
            assert data["error"]["type"], f"{step}: {name}"
        elif data["type"].startswith("response.") or data["type"] == "error":
            parsed = OPENAI_EVENT.validate_python(data)
            response = getattr(parsed, "response", None)
            if response is not None:
                assert response.id.startswith("resp_acme_"), f"{step}: {name} uses a synthetic id"
        else:
            parsed = ANTHROPIC_EVENT.validate_python(data)
            if parsed.type == "message_start":
                assert parsed.message.id.startswith("msg_acme_"), f"{step}: {name} uses a synthetic id"
    if "breaks_after" in reply:
        breaks_after = reply["breaks_after"]
        assert type(breaks_after) is int and 0 < breaks_after < len(reply["events"]), f"{step}: {name}"


# A successful reply's body, by the field that says what it is, with the SDK type that reads it and the start of its
# synthetic id. A token count from the Messages API has no such field: it is only {"input_tokens": n}.
BODIES = {
    ("object", "response"): (openai.types.responses.Response, "resp_acme_"),
    ("object", "response.input_tokens"): (openai.types.responses.InputTokenCountResponse, None),
    ("type", "message"): (anthropic.types.Message, "msg_acme_"),
    ("type", "model"): (anthropic.types.ModelInfo, None),
    ("type", "message_batch"): (anthropic.types.messages.MessageBatch, "msgbatch_acme_"),
}


def check_body(step, name, body):
    if "done" in body and "message" in body:
        # An Ollama /api/chat reply, read by the Ollama client's own type.
        ollama.ChatResponse.model_validate(body)
        return
    if set(body) == {"input_tokens"}:
        anthropic.types.MessageTokensCount.model_validate(body, strict=False)
        return
    kinds = [kind for kind in BODIES if body.get(kind[0]) == kind[1]]
    assert len(kinds) == 1, f"{step}: {name} is not a reply this check knows"
    model, prefix = BODIES[kinds[0]]
    model.model_validate(body, strict=False)
    if prefix:
        assert body["id"].startswith(prefix), f"{step}: {name} uses a synthetic id"


def check_lines(step, name, lines):
    """A recorded JSONL file: Anthropic batch results, read with the SDK's type, or OpenAI batch output lines, whose
    shape the pinned SDK does not type, so only their ids and any Response body are checked."""
    for line in lines:
        if "done" in line:
            ollama.ChatResponse.model_validate(line)
            continue
        if set(line) == {"error"}:
            assert isinstance(line["error"], str), f"{step}: {name}"
            continue
        if "result" in line:
            item = anthropic.types.messages.MessageBatchIndividualResponse.model_validate(line, strict=False)
            if item.result.type == "succeeded":
                assert item.result.message.id.startswith("msg_acme_"), f"{step}: {name}"
            continue
        assert line["id"].startswith("batch_req_acme_") and line["custom_id"], f"{step}: {name}"
        response = line.get("response")
        if response and response["status_code"] == 200:
            check_body(step, name, response["body"])
            assert response["request_id"].startswith("req_acme_"), f"{step}: {name}"


@pytest.mark.parametrize(
    "step", [step for step in HANDS_ON if (EXERCISES / step / "problem" / "recorded.json").exists()]
)
def test_every_recorded_reply_has_the_shape_the_sdk_reads(step):
    recorded = json.loads((EXERCISES / step / "problem" / "recorded.json").read_text(encoding="utf-8"))
    # Each file says what it holds: invented replies, in the provider's shape, never a real model's words.
    assert "Invented" in recorded.pop("_about", ""), f"{step}: recorded.json has no _about note"
    for name, reply in recorded.items():
        assert "headers" not in reply.get("request", {}), f"{step}: {name} keeps the request's headers"
        if "events" in reply:
            check_stream(step, name, reply)
            continue
        if "lines" in reply:
            check_lines(step, name, reply["lines"])
        elif reply["status"] == 200:
            check_body(step, name, reply["body"])
        else:
            error = reply["body"]["error"]
            # Ollama's error body is {"error": "<words>"}; the providers' give an object with a type or a code.
            assert (isinstance(error, str) and error) or error.get("type") or error.get("code"), f"{step}: {name}"
        for header in ("request-id", "x-request-id"):
            if header in reply.get("headers", {}):
                assert reply["headers"][header].startswith("req_acme_"), f"{step}: {name} {header}"
        assert not {"authorization", "x-api-key"} & {key.lower() for key in reply.get("headers", {})}


def stream_recording(**changes):
    events = [
        {"event": "ping", "data": {"type": "ping"}},
        {"event": "ping", "data": {"type": "ping"}},
        {"event": "ping", "data": {"type": "ping"}},
    ]
    return {"status": 200, "headers": {"content-type": "text/event-stream"}, "events": events, **changes}


@pytest.mark.parametrize("breaks_after", [1.5, True, 0, 3, "1"])
def test_a_stream_recording_breaks_after_a_whole_number_of_its_events(breaks_after):
    with pytest.raises(AssertionError):
        check_stream("test", "made", stream_recording(breaks_after=breaks_after))
    check_stream("test", "made", stream_recording(breaks_after=2))


def test_a_stream_recording_may_not_carry_a_credential_header():
    with pytest.raises(AssertionError):
        check_stream("test", "made", stream_recording(headers={"content-type": "text/event-stream", "x-api-key": "k"}))
