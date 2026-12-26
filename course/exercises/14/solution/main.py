"""Step 1.3: record a real reply once, scrubbed of keys, ids and personal data, then replay it in tests for ever.

The tests need no network, no key and no money: the "provider" they record from is a fake made with httpx2's
MockTransport. Recording a real reply is optional, and only you start it:

    python main.py ollama           free: a model on this computer, through Ollama's Anthropic-compatible endpoint
    python main.py ollama-openai    free: the same model, through Ollama's OpenAI-compatible Responses endpoint
    python main.py anthropic        costs money: reads your key from the environment
    python main.py openai           costs money: reads your key from the environment

Each sends one short invented guest message, and saves the scrubbed recording to my-recording.json.
"""

import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import openai

RECORDED = Path(__file__).with_name("recorded.json")
MY_RECORDING = Path(__file__).with_name("my-recording.json")

# The only reply header a recording keeps as it is. The request id is kept under its own name, with a synthetic value.
KEPT_HEADERS = ("content-type",)
# Anthropic names the request id `request-id`, OpenAI `x-request-id`.
REQUEST_ID_HEADERS = ("request-id", "x-request-id")
# Text that looks like a real key, as in the repository's own tests: "sk-", an optional "ant-" or "proj-", then at
# least 24 letters, digits, "_" or "-".
KEY_PATTERN = re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}")
# The id prefixes the two APIs use: messages, responses, requests, reasoning items, tool calls and conversations. A
# synthetic id keeps one of these; any other prefix could be personal ("Ada_42"), so it becomes "id".
ID_PREFIXES = ("msg", "resp", "req", "rs", "toolu", "srvtoolu", "call", "fc", "conv")

# Where Ollama answers on this computer: 11434 is Ollama's own default port.
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "llama3.2"
# Model names from the SDKs' own types and README. Which models are current, and what they cost, are on the
# providers' models and pricing pages: check them before you spend money.
ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6.2-sol"
# A short reply keeps a paid recording cheap: at most this many output tokens.
MAX_TOKENS = 100
INSTRUCTIONS = "You draft short, friendly replies to guest messages for the front desk of the Acme Riverside Hotel."
# The invented guest message that a live recording sends, and what the recorder puts in place of the guest's name.
MESSAGE = "Guest's first name: Ada\n\nHello, what time does breakfast start on Sunday?"
STAND_INS = {"Ada": "Guest"}

# What the credential report says about each variable the SDKs read, when it is set. Never a key or a token.
CREDENTIALS = {
    "ANTHROPIC_API_KEY": "Only `python main.py anthropic` uses it, and it costs money.",
    "ANTHROPIC_AUTH_TOKEN": "The recorder never uses it: it passes a key in code, so the SDK looks for no other key.",
    "ANTHROPIC_PROFILE": "It names a saved profile. The recorder never uses it.",
    "ANTHROPIC_CONFIG_DIR": "It says where saved profiles are. The recorder never uses it.",
    "ANTHROPIC_BASE_URL": "It says where the SDK sends requests, and so your key. A paid recording passes the address.",
    "ANTHROPIC_CUSTOM_HEADERS": "It adds headers to every request, which can carry a credential. Recording waits.",
    "ANTHROPIC_WEBHOOK_SIGNING_KEY": "It is a secret for checking webhooks. The recorder never uses it.",
    "OPENAI_API_KEY": "Only `python main.py openai` uses it, and it costs money.",
    "OPENAI_ADMIN_KEY": "The OpenAI SDK reads it even when a key is passed in code. The recorder never sends it.",
    "OPENAI_BASE_URL": "It says where the SDK sends requests, and so your key. A paid recording passes the address.",
    "OPENAI_CUSTOM_HEADERS": "It adds headers to every request, which can carry a credential. Recording waits.",
    "OPENAI_ORG_ID": "It names an organisation, sent with every request. The recorder never saves request headers.",
    "OPENAI_PROJECT_ID": "It names a project, sent with every request. The recorder never saves request headers.",
    "OPENAI_WEBHOOK_SECRET": "It is a secret for checking webhooks. The recorder never uses it.",
}
# Variables whose headers the SDKs add to every request, even over a key passed in code: a recording waits until
# they are unset.
CUSTOM_HEADERS = ("ANTHROPIC_CUSTOM_HEADERS", "OPENAI_CUSTOM_HEADERS")
# The providers' public addresses, passed in code for a paid recording, so a *_BASE_URL variable cannot move the key.
ANTHROPIC_URL = "https://api.anthropic.com"
OPENAI_URL = "https://api.openai.com/v1"
FEDERATION = "Anthropic workload identity (a federation rule, an organisation and an identity token)"
NOTHING_FOUND = "No provider credentials found. The course does not need any."


class NoRecording(Exception):
    """A request that the replayer has no recording for."""


class MissingKey(Exception):
    """A paid recording asked for, with no key in the environment."""


class CustomHeadersSet(Exception):
    """A recording asked for while a variable adds headers, which can carry a credential, to every request."""


class Scrubber:
    """Turns one real exchange (a request and its reply) into a recording that is safe to commit.

    One Scrubber records a whole session, so a real id that appears twice (a reply's id, then the same id in a later
    request's `previous_response_id`) gets the same synthetic id both times.
    """

    def __init__(self, stand_ins: Mapping[str, str] | None = None) -> None:
        self.stand_ins = dict(stand_ins or {})
        self.ids: dict[str, str] = {}

    def synthetic_id(self, real: str) -> str:
        """The synthetic id for a real one: its prefix, then `_acme_recorded_` and a number. Given: nothing to write.

        "msg_01Xy…" becomes "msg_acme_recorded_01", "req_011C…" the next number, and so on. An id whose prefix is
        not one of ID_PREFIXES, or that has no "_", gets the prefix "id": "Ada_42" becomes "id_acme_recorded_03".
        An id that is not text raises TypeError.
        """
        if not isinstance(real, str):
            raise TypeError(f"an id must be text, not {type(real).__name__}")
        if real not in self.ids:
            prefix = real.split("_", 1)[0]
            prefix = prefix if "_" in real and prefix in ID_PREFIXES else "id"
            self.ids[real] = f"{prefix}_acme_recorded_{len(self.ids) + 1:02}"
        return self.ids[real]

    def clean_path(self, path: str) -> str:
        """A URL path with each segment that is an id (one of ID_PREFIXES, then "_") made synthetic, with the same
        ids as the bodies, so "/v1/responses/resp_01" and a body's "resp_01" agree. Given: nothing to write."""
        return "/".join(
            self.synthetic_id(part) if "_" in part and part.split("_", 1)[0] in ID_PREFIXES else part
            for part in path.split("/")
        )

    def clean(self, value: Any) -> Any:
        """A copy of a JSON value with every id made synthetic and every personal value replaced.

        - In an object, the value of a key named "id", or ending in "_id", that is a string becomes
          `synthetic_id(value)`. Every other value is cleaned the same way, at any depth.
        - In a list, every item is cleaned.
        - In a string, each key of `stand_ins` is replaced by its stand-in.
        - Anything else (numbers, true, false, null) stays as it is.
        """
        if isinstance(value, dict):
            return {
                key: self.synthetic_id(item)
                if (key == "id" or key.endswith("_id")) and isinstance(item, str)
                else self.clean(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [self.clean(item) for item in value]
        if isinstance(value, str):
            for real, stand_in in self.stand_ins.items():
                value = value.replace(real, stand_in)
            return value
        return value

    def recording(self, request: httpx2.Request, response: httpx2.Response) -> dict[str, Any]:
        """The recording of one exchange, in this shape:

            {"request": {"method": ..., "path": ..., "body": ...}, "status": ..., "headers": {...}, "body": ...}

        - "request" holds the method, the URL's path (no host, no query) cleaned with `clean_path`, and the JSON body,
          cleaned, or None when the request has no body. It holds no request headers at all: they carry the key.
        - "headers" holds only the reply's KEPT_HEADERS that it has, and each of REQUEST_ID_HEADERS that it has,
          under the same name, with a synthetic id as its value.
        - "body" is the reply's JSON, cleaned.
        - A recording that still holds anything matching KEY_PATTERN raises ValueError, and is never returned.
        """
        headers = {name: response.headers[name] for name in KEPT_HEADERS if name in response.headers}
        for name in REQUEST_ID_HEADERS:
            if name in response.headers:
                headers[name] = self.synthetic_id(response.headers[name])
        saved = {
            "request": {
                "method": request.method,
                "path": self.clean_path(request.url.path),
                "body": self.clean(json.loads(request.content)) if request.content else None,
            },
            "status": response.status_code,
            "headers": headers,
            "body": self.clean(response.json()),
        }
        if KEY_PATTERN.search(json.dumps(saved)):
            raise ValueError("the recording still holds something that looks like a key")
        return saved


def replayer(recordings: Sequence[Mapping[str, Any]]) -> Callable[[httpx2.Request], httpx2.Response]:
    """A handler for httpx2.MockTransport that answers each request from its recording, and nothing else.

    A request matches a recording when its method (POST, GET, DELETE and so on), URL path and JSON body (None when
    it has none) are equal to the recording's "request". Each recording answers once: the first one not yet used that
    matches. A request that no unused recording matches raises NoRecording, with the message
    "no recording for <method> <path>" and never the body, which can hold a guest's words.
    """
    unused = list(recordings)

    def answer(request: httpx2.Request) -> httpx2.Response:
        wanted = {
            "method": request.method,
            "path": request.url.path,
            "body": json.loads(request.content) if request.content else None,
        }
        for index, recording in enumerate(unused):
            if recording["request"] == wanted:
                del unused[index]
                return httpx2.Response(recording["status"], headers=recording["headers"], json=recording["body"])
        raise NoRecording(f"no recording for {request.method} {request.url.path}")

    return answer


def config_dir(env: Mapping[str, str], home: Path, platform: str = sys.platform) -> Path:
    """Where the Anthropic SDK looks for saved profiles, as anthropic 2.25.0 decides. Given: nothing to write.

    ANTHROPIC_CONFIG_DIR when it is set; otherwise `%APPDATA%\\Anthropic` on Windows, and `~/.config/anthropic` on
    Linux and macOS.
    """
    if env.get("ANTHROPIC_CONFIG_DIR", "").strip():
        return Path(env["ANTHROPIC_CONFIG_DIR"])
    if platform == "win32":
        appdata = env.get("APPDATA", "").strip()
        return (Path(appdata) if appdata else home / "AppData" / "Roaming") / "Anthropic"
    return home / ".config" / "anthropic"


def credential_report(env: Mapping[str, str], home: Path, platform: str = sys.platform) -> list[str]:
    """One line for each credential and setting the SDKs could find on this computer, never showing a key or a token.

    In this order, and only for what is found:
    - each of the Anthropic names in CREDENTIALS that is set: "<name>: set. <what CREDENTIALS says>";
    - workload identity, when ANTHROPIC_FEDERATION_RULE_ID and ANTHROPIC_ORGANIZATION_ID are set, with
      ANTHROPIC_IDENTITY_TOKEN or ANTHROPIC_IDENTITY_TOKEN_FILE: "<FEDERATION>: set. The recorder never uses it.";
    - a saved profile: the profile is ANTHROPIC_PROFILE when it is set, otherwise the text of the file
      `active_config` in the config folder, stripped, when it has any, otherwise "default". When
      `configs/<profile>.json` or `credentials/<profile>.json` is a file in the config folder (see config_dir):
      "Anthropic profile <profile>: saved on this computer. The recorder never uses it." (a profile's name is shown;
      the credential inside it never is);
    - each of the OpenAI names in CREDENTIALS that is set, the same way as the Anthropic ones.

    A variable that is empty or only spaces is not set. When nothing is found: [NOTHING_FOUND].
    """

    def is_set(name: str) -> bool:
        return bool(env.get(name, "").strip())

    def line(name: str) -> str:
        return f"{name}: set. {CREDENTIALS[name]}"

    lines = [line(name) for name in CREDENTIALS if name.startswith("ANTHROPIC_") and is_set(name)]
    if (
        is_set("ANTHROPIC_FEDERATION_RULE_ID")
        and is_set("ANTHROPIC_ORGANIZATION_ID")
        and (is_set("ANTHROPIC_IDENTITY_TOKEN") or is_set("ANTHROPIC_IDENTITY_TOKEN_FILE"))
    ):
        lines.append(f"{FEDERATION}: set. The recorder never uses it.")
    folder = config_dir(env, home, platform)
    pointer = folder / "active_config"
    active = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else ""
    profile = env.get("ANTHROPIC_PROFILE", "").strip() or active or "default"
    if (folder / "configs" / f"{profile}.json").is_file() or (folder / "credentials" / f"{profile}.json").is_file():
        lines.append(f"Anthropic profile {profile}: saved on this computer. The recorder never uses it.")
    lines += [line(name) for name in CREDENTIALS if name.startswith("OPENAI_") and is_set(name)]
    return lines or [NOTHING_FOUND]


class RecordingTransport(httpx2.BaseTransport):
    """Sends each request through another transport, and keeps a scrubbed recording of it. Given: nothing to write."""

    def __init__(self, inner: httpx2.BaseTransport, scrubber: Scrubber) -> None:
        self.inner = inner
        self.scrubber = scrubber
        self.saved: list[dict[str, Any]] = []

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        response = self.inner.handle_request(request)
        response.read()
        self.saved.append(self.scrubber.recording(request, response))
        return response


def live_client(target: str, env: Mapping[str, str]) -> tuple[anthropic.Anthropic | openai.OpenAI, RecordingTransport]:
    """A client for a real recording, with a RecordingTransport around the real network. Given: nothing to write.

    Every client gets its key in code, so the SDK looks for no token, profile or other key. Ollama needs no key, so
    it gets the placeholder "ollama". A paid target reads its own key from `env`, and raises MissingKey without it,
    and gets the provider's public address in code, so ANTHROPIC_BASE_URL or OPENAI_BASE_URL cannot send the key
    elsewhere. While a variable in CUSTOM_HEADERS is set, nothing is recorded: CustomHeadersSet. No client retries.
    """
    custom = [name for name in CUSTOM_HEADERS if name in env]
    if custom:
        raise CustomHeadersSet(f"{', '.join(custom)} adds headers to every request, even over the key. Unset it first.")
    recorder = RecordingTransport(httpx2.HTTPTransport(), Scrubber(STAND_INS))
    http_client = httpx2.Client(transport=recorder, timeout=60)
    if target == "ollama":
        return (
            anthropic.Anthropic(api_key="ollama", base_url=OLLAMA_URL, http_client=http_client, max_retries=0),
            recorder,
        )
    if target == "ollama-openai":
        return (
            openai.OpenAI(api_key="ollama", base_url=f"{OLLAMA_URL}/v1", http_client=http_client, max_retries=0),
            recorder,
        )
    names = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
    if target not in names:
        raise ValueError(f"unknown target: {target}")
    key = env.get(names[target], "").strip()
    if not key:
        raise MissingKey(f"{names[target]} is not set. A paid recording needs your own key; `ollama` is free.")
    if target == "anthropic":
        return anthropic.Anthropic(
            api_key=key, base_url=ANTHROPIC_URL, http_client=http_client, max_retries=0
        ), recorder
    return openai.OpenAI(api_key=key, base_url=OPENAI_URL, http_client=http_client, max_retries=0), recorder


def record(target: str, env: Mapping[str, str]) -> list[dict[str, Any]]:
    """Send MESSAGE once to the target, and return the scrubbed recording. Given: nothing to write."""
    client, recorder = live_client(target, env)
    if isinstance(client, anthropic.Anthropic):
        model = OLLAMA_MODEL if target == "ollama" else ANTHROPIC_MODEL
        client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=INSTRUCTIONS,
            messages=[{"role": "user", "content": MESSAGE}],
        )
    else:
        model = OLLAMA_MODEL if target == "ollama-openai" else OPENAI_MODEL
        client.responses.create(
            model=model, instructions=INSTRUCTIONS, input=MESSAGE, max_output_tokens=MAX_TOKENS, store=False
        )
    return recorder.saved


if __name__ == "__main__":
    for text in credential_report(os.environ, Path.home()):
        print(text)
    if len(sys.argv) < 2:
        print("Nothing recorded. To record one real reply: python main.py ollama (free), or see the lesson.")
        sys.exit(0)
    try:
        saved = record(sys.argv[1], os.environ)
    except (MissingKey, CustomHeadersSet, ValueError) as error:
        sys.exit(str(error))
    except (anthropic.APIError, openai.APIError) as error:
        sys.exit(f"The recording failed: {type(error).__name__}. Is the target running, and is the model there?")
    MY_RECORDING.write_text(json.dumps({"mine": saved[-1]}, indent=2) + "\n", encoding="utf-8")
    print(f"Saved one scrubbed recording to {MY_RECORDING.name}. Read it before you commit it anywhere.")
