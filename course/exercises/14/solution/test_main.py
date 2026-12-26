"""Tests for step 1.3. The "provider" is a fake made with httpx2.MockTransport: no network, no API key, no cost."""

import json
from pathlib import Path

import anthropic
import httpx2
import openai
import pytest

from main import (
    CREDENTIALS,
    CUSTOM_HEADERS,
    FEDERATION,
    NOTHING_FOUND,
    RECORDED,
    CustomHeadersSet,
    MissingKey,
    NoRecording,
    RecordingTransport,
    Scrubber,
    credential_report,
    live_client,
    replayer,
)

FAKE_KEY = "test-key-not-real"
GUEST = "Guest's first name: Ada\n\nHello, what time does breakfast start on Sunday?"
SCRUBBED_GUEST = "Guest's first name: Guest\n\nHello, what time does breakfast start on Sunday?"


def live_reply(request: httpx2.Request) -> httpx2.Response:
    """What a real provider sends back: real-looking ids, an organisation header and a cookie."""
    return httpx2.Response(
        200,
        headers={
            "content-type": "application/json",
            "request-id": "req_011CZq8sRealLooking",
            "anthropic-organization-id": "a1b2c3d4-real-looking",
            "set-cookie": "session=real-looking; Secure",
        },
        json={
            "id": "msg_01HxRealLooking",
            "type": "message",
            "role": "assistant",
            "model": "llama3.2",
            "content": [{"type": "text", "text": "Hello Ada! Breakfast on Sunday starts at 7:30."}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 41, "output_tokens": 15},
        },
    )


def record_one() -> tuple[dict, anthropic.types.Message]:
    recorder = RecordingTransport(httpx2.MockTransport(live_reply), Scrubber({"Ada": "Guest"}))
    client = anthropic.Anthropic(api_key=FAKE_KEY, http_client=httpx2.Client(transport=recorder), max_retries=0)
    message = client.messages.create(model="llama3.2", max_tokens=100, messages=[{"role": "user", "content": GUEST}])
    return recorder.saved[0], message


# Scrubber: what a recording keeps.


def test_the_sdk_still_gets_the_real_reply_while_it_is_recorded():
    _, message = record_one()
    assert message.content[0].text == "Hello Ada! Breakfast on Sunday starts at 7:30."  # type: ignore[union-attr]


def test_a_recording_has_the_request_the_status_the_headers_and_the_body():
    saved, _ = record_one()
    assert sorted(saved) == ["body", "headers", "request", "status"]
    assert saved["request"] == {
        "method": "POST",
        "path": "/v1/messages",
        "body": {"max_tokens": 100, "messages": [{"role": "user", "content": SCRUBBED_GUEST}], "model": "llama3.2"},
    }
    assert saved["status"] == 200


def test_no_request_header_is_saved_so_the_key_never_is():
    saved, _ = record_one()
    text = json.dumps(saved)
    assert FAKE_KEY not in text
    assert "authorization" not in text.lower() and "x-api-key" not in text.lower()


def test_only_the_content_type_and_a_synthetic_request_id_are_kept_from_the_reply_headers():
    saved, _ = record_one()
    assert saved["headers"] == {"content-type": "application/json", "request-id": "req_acme_recorded_01"}


def test_the_reply_id_becomes_synthetic():
    saved, _ = record_one()
    assert saved["body"]["id"] == "msg_acme_recorded_02"
    assert "RealLooking" not in json.dumps(saved)


def test_the_guests_name_is_replaced_in_the_request_and_the_reply():
    saved, _ = record_one()
    assert saved["body"]["content"][0]["text"] == "Hello Guest! Breakfast on Sunday starts at 7:30."
    assert "Ada" not in json.dumps(saved)


def test_the_same_real_id_gets_the_same_synthetic_id_every_time():
    scrubber = Scrubber()
    first = scrubber.clean({"id": "resp_68a1"})
    later = scrubber.clean({"previous_response_id": "resp_68a1", "input": "And on Monday?"})
    assert first == {"id": "resp_acme_recorded_01"}
    assert later == {"previous_response_id": "resp_acme_recorded_01", "input": "And on Monday?"}


def test_ids_are_scrubbed_at_any_depth_and_by_any_name_that_ends_in_id():
    scrubber = Scrubber()
    cleaned = scrubber.clean(
        {
            "content": [{"type": "tool_use", "id": "toolu_01Real", "name": "breakfast_times"}],
            "metadata": {"user_id": "guest-7f3a"},
            "tool_use_id": "toolu_01Real",
        }
    )
    assert cleaned == {
        "content": [{"type": "tool_use", "id": "toolu_acme_recorded_01", "name": "breakfast_times"}],
        "metadata": {"user_id": "id_acme_recorded_02"},
        "tool_use_id": "toolu_acme_recorded_01",
    }


def test_an_id_that_is_not_text_stays_as_it_is():
    assert Scrubber().clean({"id": 7, "tool_use_id": None, "previous_id": ["x"]}) == {
        "id": 7,
        "tool_use_id": None,
        "previous_id": ["x"],
    }


def test_synthetic_id_refuses_an_id_that_is_not_text():
    with pytest.raises(TypeError, match="an id must be text"):
        Scrubber().synthetic_id(7)  # type: ignore[arg-type]


def test_numbers_booleans_and_null_stay_as_they_are():
    assert Scrubber({"1": "x"}).clean({"n": 1, "ok": True, "none": None, "ids": [3]}) == {
        "n": 1,
        "ok": True,
        "none": None,
        "ids": [3],
    }


def test_every_stand_in_is_used():
    scrubber = Scrubber({"Ada": "Guest", "Lovelock": "Surname", "214": "100"})
    assert scrubber.clean(["Ada Lovelock, room 214"]) == ["Guest Surname, room 100"]


def test_a_recording_that_still_holds_something_like_a_key_is_refused():
    key_like = "sk-ant-" + "x" * 30

    def leaks(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"id": "msg_01", "note": f"your key is {key_like}"})

    scrubber = Scrubber()
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages", json={"model": "m"})
    with pytest.raises(ValueError, match="looks like a key"):
        scrubber.recording(request, leaks(request))


def test_a_request_without_a_body_is_saved_with_none_and_ids_in_its_path_made_synthetic():
    scrubber = Scrubber()
    request = httpx2.Request("GET", "https://api.openai.com/v1/responses/resp_01?include=x")
    saved = scrubber.recording(request, httpx2.Response(200, headers={"x-request-id": "req_7"}, json={"id": "resp_01"}))
    assert saved["request"] == {"method": "GET", "path": "/v1/responses/resp_acme_recorded_02", "body": None}
    assert saved["headers"] == {"content-type": "application/json", "x-request-id": "req_acme_recorded_01"}
    assert saved["body"] == {"id": "resp_acme_recorded_02"}


def test_a_later_get_with_the_synthetic_id_finds_its_recording():
    scrubber = Scrubber()
    request = httpx2.Request("GET", "https://api.openai.com/v1/responses/resp_01")
    saved = scrubber.recording(request, httpx2.Response(200, json={"id": "resp_01"}))
    answer = replayer([saved])
    reply = answer(httpx2.Request("GET", f"http://127.0.0.1:11434/v1/responses/{saved['body']['id']}"))
    assert reply.json() == {"id": "resp_acme_recorded_01"}


def test_an_id_whose_prefix_is_not_a_known_one_gets_a_neutral_prefix():
    # "Ada_42" chooses its own prefix, and it can be personal: only the APIs' own prefixes are kept.
    scrubber = Scrubber({"Ada": "Guest"})
    assert scrubber.clean({"user_id": "Ada_42", "id": "msg_01"}) == {
        "user_id": "id_acme_recorded_01",
        "id": "msg_acme_recorded_02",
    }


# replayer: answer from the recordings, and refuse anything else.


def recordings() -> dict:
    return json.loads(RECORDED.read_text(encoding="utf-8"))


def replay_client(*names: str) -> anthropic.Anthropic:
    answer = replayer([recordings()[name] for name in names])
    return anthropic.Anthropic(
        api_key=FAKE_KEY,
        base_url="http://127.0.0.1:11434",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )


def ask_anthropic(client: anthropic.Anthropic, text: str) -> anthropic.types.Message:
    return client.messages.create(
        model="llama3.2",
        max_tokens=100,
        system=recordings()["anthropic_breakfast"]["request"]["body"]["system"],
        messages=[{"role": "user", "content": text}],
    )


def test_a_request_with_a_recording_gets_its_reply():
    message = ask_anthropic(replay_client("anthropic_breakfast"), SCRUBBED_GUEST)
    assert message.content[0].text == "Hello Guest! Breakfast on Sunday starts at 7:30 in the river room."  # type: ignore[union-attr]
    assert message._request_id == "req_acme_recorded_01"


def test_the_replayer_picks_the_recording_that_matches_not_the_first():
    client = replay_client("anthropic_breakfast", "anthropic_parking")
    message = ask_anthropic(client, "Guest's first name: Guest\n\nCan I park my car at the hotel?")
    assert "car park" in message.content[0].text  # type: ignore[union-attr]


def test_the_openai_sdk_replays_through_the_same_replayer():
    answer = replayer([recordings()["openai_breakfast"]])
    client = openai.OpenAI(
        api_key=FAKE_KEY,
        base_url="http://127.0.0.1:11434/v1",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
        max_retries=0,
    )
    body = recordings()["openai_breakfast"]["request"]["body"]
    response = client.responses.create(
        model=body["model"],
        instructions=body["instructions"],
        input=body["input"],
        max_output_tokens=body["max_output_tokens"],
        store=False,
    )
    assert response.output_text == "Hello Guest, breakfast on Sunday is served from 7:30."


def test_a_request_with_no_recording_is_refused():
    client = replay_client("anthropic_breakfast")
    # The SDK wraps the replayer's error in its own connection error; the cause says which request had no recording.
    with pytest.raises(anthropic.APIConnectionError) as raised:
        ask_anthropic(client, "Guest's first name: Guest\n\nIs the spa open late?")
    assert isinstance(raised.value.__cause__, NoRecording)


def test_the_refusal_names_the_method_and_path_and_never_the_body():
    answer = replayer([recordings()["anthropic_breakfast"]])
    request = httpx2.Request("POST", "http://127.0.0.1:11434/v1/messages", json={"note": "room 214, card 4242"})
    with pytest.raises(NoRecording) as raised:
        answer(request)
    assert str(raised.value) == "no recording for POST /v1/messages"


def test_a_different_model_or_path_is_a_different_request():
    answer = replayer([recordings()["anthropic_breakfast"]])
    body = dict(recordings()["anthropic_breakfast"]["request"]["body"], model="claude-haiku-5-5")
    with pytest.raises(NoRecording):
        answer(httpx2.Request("POST", "http://127.0.0.1:11434/v1/messages", json=body))
    with pytest.raises(NoRecording):
        answer(httpx2.Request("POST", "http://127.0.0.1:11434/v1/complete", json=body | {"model": "llama3.2"}))


def test_the_method_is_part_of_the_match():
    scrubber = Scrubber()
    get = httpx2.Request("GET", "https://api.openai.com/v1/responses/resp_01")
    answer = replayer([scrubber.recording(get, httpx2.Response(200, json={"id": "resp_01"}))])
    with pytest.raises(NoRecording, match="no recording for DELETE /v1/responses/resp_acme_recorded_01"):
        answer(httpx2.Request("DELETE", "http://127.0.0.1:11434/v1/responses/resp_acme_recorded_01"))
    assert answer(httpx2.Request("GET", "http://127.0.0.1:11434/v1/responses/resp_acme_recorded_01")).status_code == 200


def test_each_recording_answers_once():
    client = replay_client("anthropic_breakfast")
    ask_anthropic(client, SCRUBBED_GUEST)
    with pytest.raises(anthropic.APIConnectionError):
        ask_anthropic(client, SCRUBBED_GUEST)


def test_the_same_request_twice_gets_its_recordings_in_order():
    first, second = dict(recordings()["anthropic_breakfast"]), dict(recordings()["anthropic_breakfast"])
    second["body"] = dict(second["body"], id="msg_acme_recorded_99")
    client = anthropic.Anthropic(
        api_key=FAKE_KEY,
        base_url="http://127.0.0.1:11434",
        http_client=httpx2.Client(transport=httpx2.MockTransport(replayer([first, second]))),
        max_retries=0,
    )
    assert [ask_anthropic(client, SCRUBBED_GUEST).id for _ in range(2)] == [
        "msg_acme_recorded_02",
        "msg_acme_recorded_99",
    ]


# credential_report: every credential the SDKs could find, never a value.


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path


def test_nothing_set_and_nothing_saved_is_the_normal_case(home):
    assert credential_report({}, home, platform="linux") == [NOTHING_FOUND]


def test_every_variable_the_sdks_read_is_reported_in_order(home):
    env = {name: "acme-test-value-7f3a" for name in CREDENTIALS}
    assert credential_report(env, home, platform="linux") == [
        f"{name}: set. {note}" for name, note in CREDENTIALS.items()
    ]


@pytest.mark.parametrize(
    "name",
    [
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_PROFILE",
        "ANTHROPIC_CONFIG_DIR",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_CUSTOM_HEADERS",
        "ANTHROPIC_WEBHOOK_SIGNING_KEY",
        "OPENAI_ADMIN_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_CUSTOM_HEADERS",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
        "OPENAI_WEBHOOK_SECRET",
    ],
)
def test_the_credentials_beyond_the_two_api_keys_are_covered(name, home):
    assert credential_report({name: "x"}, home, platform="linux") == [f"{name}: set. {CREDENTIALS[name]}"]


def test_a_value_is_never_shown(home):
    env = {name: f"acme-secret-{index}" for index, name in enumerate(CREDENTIALS)}
    assert not any("acme-secret" in line for line in credential_report(env, home, platform="linux"))


def test_a_variable_of_only_spaces_is_not_set(home):
    assert credential_report({"OPENAI_ADMIN_KEY": "  "}, home, platform="linux") == [NOTHING_FOUND]


def test_workload_identity_needs_a_rule_an_organisation_and_a_token(home):
    partial = {"ANTHROPIC_FEDERATION_RULE_ID": "x", "ANTHROPIC_ORGANIZATION_ID": "y"}
    assert credential_report(partial, home, platform="linux") == [NOTHING_FOUND]
    whole = partial | {"ANTHROPIC_IDENTITY_TOKEN_FILE": "/run/token"}
    assert credential_report(whole, home, platform="linux") == [f"{FEDERATION}: set. The recorder never uses it."]


def saved_profile(folder: Path, profile: str, kind: str = "configs") -> None:
    (folder / kind).mkdir(parents=True, exist_ok=True)
    (folder / kind / f"{profile}.json").write_text("{}", encoding="utf-8")


def profile_line(profile: str) -> str:
    return f"Anthropic profile {profile}: saved on this computer. The recorder never uses it."


def test_a_default_profile_in_the_config_folder_is_found(home):
    saved_profile(home / ".config" / "anthropic", "default")
    assert credential_report({}, home, platform="linux") == [profile_line("default")]


def test_a_saved_credentials_file_is_found_too(home):
    saved_profile(home / ".config" / "anthropic", "default", kind="credentials")
    assert credential_report({}, home, platform="darwin") == [profile_line("default")]


def test_the_active_config_file_names_the_profile(home):
    folder = home / ".config" / "anthropic"
    saved_profile(folder, "front-desk")
    (folder / "active_config").write_text("front-desk\n", encoding="utf-8")
    assert credential_report({}, home, platform="linux") == [profile_line("front-desk")]


def test_anthropic_profile_names_the_profile_before_the_active_config(home):
    folder = home / ".config" / "anthropic"
    saved_profile(folder, "night-shift")
    (folder / "active_config").write_text("front-desk", encoding="utf-8")
    assert credential_report({"ANTHROPIC_PROFILE": "night-shift"}, home, platform="linux") == [
        f"ANTHROPIC_PROFILE: set. {CREDENTIALS['ANTHROPIC_PROFILE']}",
        profile_line("night-shift"),
    ]


def test_anthropic_config_dir_says_where_to_look(home):
    elsewhere = home / "elsewhere"
    saved_profile(elsewhere, "default")
    saved_profile(home / ".config" / "anthropic", "ignored")
    assert credential_report({"ANTHROPIC_CONFIG_DIR": str(elsewhere)}, home, platform="linux") == [
        f"ANTHROPIC_CONFIG_DIR: set. {CREDENTIALS['ANTHROPIC_CONFIG_DIR']}",
        profile_line("default"),
    ]


def test_on_windows_appdata_says_where_the_config_folder_is(home):
    appdata = home / "Roaming-elsewhere"
    saved_profile(appdata / "Anthropic", "default")
    assert credential_report({"APPDATA": str(appdata)}, home, platform="win32") == [profile_line("default")]
    assert credential_report({}, home, platform="win32") == [NOTHING_FOUND]


def test_on_windows_the_config_folder_is_under_appdata(home):
    saved_profile(home / "AppData" / "Roaming" / "Anthropic", "default")
    assert credential_report({}, home, platform="win32") == [profile_line("default")]
    assert credential_report({}, home, platform="linux") == [NOTHING_FOUND]


# live_client: what a real recording would use. Nothing here is sent.


def test_ollama_needs_no_key_and_runs_on_this_computer():
    client, _ = live_client("ollama", {})
    assert isinstance(client, anthropic.Anthropic)
    assert client.base_url == httpx2.URL("http://127.0.0.1:11434")
    assert client.api_key == "ollama"


def test_a_paid_recording_uses_only_the_api_key_in_the_environment():
    client, _ = live_client("anthropic", {"ANTHROPIC_API_KEY": "acme-test", "ANTHROPIC_AUTH_TOKEN": "other"})
    assert isinstance(client, anthropic.Anthropic)
    assert (client.api_key, client.auth_token, client.credentials) == ("acme-test", None, None)


@pytest.mark.parametrize("target", ["anthropic", "openai"])
def test_a_paid_recording_without_its_key_stops_before_anything_is_sent(target):
    env = {"ANTHROPIC_AUTH_TOKEN": "x", "OPENAI_ADMIN_KEY": "y"}
    with pytest.raises(MissingKey, match="is not set"):
        live_client(target, env)


@pytest.mark.parametrize("target", ["ollama", "ollama-openai", "anthropic", "openai"])
@pytest.mark.parametrize("name", CUSTOM_HEADERS)
def test_nothing_is_recorded_while_custom_headers_are_set(target, name):
    # The SDKs add these headers to every request, even over a key passed in code: tests/test_sdks.py shows it.
    env = {"ANTHROPIC_API_KEY": "acme-test", "OPENAI_API_KEY": "acme-test", name: "Authorization: Bearer other"}
    with pytest.raises(CustomHeadersSet, match=name):
        live_client(target, env)


@pytest.mark.parametrize(
    ("target", "variable", "address"),
    [
        ("anthropic", "ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
        ("openai", "OPENAI_BASE_URL", "https://api.openai.com/v1/"),
    ],
)
def test_a_paid_recording_sends_the_key_to_the_providers_public_address(target, variable, address, monkeypatch):
    monkeypatch.setenv(variable, "https://elsewhere.example")
    client, _ = live_client(target, {"ANTHROPIC_API_KEY": "acme-test", "OPENAI_API_KEY": "acme-test"})
    assert client.base_url == httpx2.URL(address)


@pytest.mark.parametrize("target", ["ollama", "ollama-openai", "anthropic", "openai"])
def test_a_live_client_never_retries(target):
    client, _ = live_client(target, {"ANTHROPIC_API_KEY": "acme-test", "OPENAI_API_KEY": "acme-test"})
    assert client.max_retries == 0
