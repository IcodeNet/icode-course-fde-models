"""Step 0.1: is this computer ready for the course, and does it need an API key? (It does not.)

Everything here runs offline. Run it with `python main.py`.
"""

import importlib.metadata
from collections.abc import Mapping

from packaging.version import InvalidVersion, Version

# The oldest release of each package that the course is tested with. requirements.lock pins these exact releases, and
# `npm run setup` installs them into course/.venv.
NEEDED = {
    "anthropic": Version("2.25.0"),
    "openai": Version("3.76.1"),
    "httpx2": Version("2.18.2"),
    "pydantic": Version("2.14.4"),
}

# The two API keys that the SDKs read from the environment when no key is passed in code. The report covers only
# these two: the Anthropic SDK can also find a token (ANTHROPIC_AUTH_TOKEN) or a saved profile (ANTHROPIC_PROFILE,
# ANTHROPIC_CONFIG_DIR and its config file), and the OpenAI SDK an admin key (OPENAI_ADMIN_KEY); Module 1 covers those.
# The course never needs any of them: a step that can use one says so with "paid-optional" in its lab.json, and its
# tests still run without it.
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")


def installed_versions(names: tuple[str, ...] = tuple(NEEDED)) -> dict[str, str | None]:
    """The installed version of each package, as text, or None when it is not installed. Given: nothing to write."""
    found: dict[str, str | None] = {}
    for name in names:
        try:
            found[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            found[name] = None
    return found


def readiness(found: Mapping[str, str | None], needed: Mapping[str, Version] = NEEDED) -> list[str]:
    """One line per problem with the packages in `needed`, each saying what to run. An empty list means ready.

    - A package that is missing, or whose version is None: "<name> is not installed. Run `npm run setup`."
    - A version that packaging cannot read: "<name> reports a version that cannot be read: <text>. Run `npm run setup`."
    - A version older than needed: "<name> <version> is older than <needed>. Run `npm run setup`."
    """
    problems = []
    for name, oldest in needed.items():
        text = found.get(name)
        if text is None:
            problems.append(f"{name} is not installed. Run `npm run setup`.")
            continue
        try:
            version = Version(text)
        except InvalidVersion:
            problems.append(f"{name} reports a version that cannot be read: {text}. Run `npm run setup`.")
            continue
        if version < oldest:
            problems.append(f"{name} {version} is older than {oldest}. Run `npm run setup`.")
    return problems


def key_report(env: Mapping[str, str], keys: tuple[str, ...] = KEYS) -> list[str]:
    """One line for each name in `keys`, saying whether it is set, and never showing its value.

    - Not set, or only spaces: "<name>: not set. The course does not need it."
    - Set: "<name>: set. Only steps marked paid-optional can use it, and only when you choose."
    """
    lines = []
    for name in keys:
        if env.get(name, "").strip():
            lines.append(f"{name}: set. Only steps marked paid-optional can use it, and only when you choose.")
        else:
            lines.append(f"{name}: not set. The course does not need it.")
    return lines


if __name__ == "__main__":
    import os

    problems = readiness(installed_versions())
    for line in problems or ["Ready: every package the course needs is installed."]:
        print(line)
    for line in key_report(os.environ):
        print(line)
