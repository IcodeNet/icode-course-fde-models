"""Step 8.8: delivery and handover of the acme-hotels guest message assistant: a pre-flight check, a CI workflow
and a handover note kept in step with the settings.

Everything here is synthetic: acme-hotels is an invented hotel group, and the pack, the prices and the cases are
invented. Nothing here calls a model. Run `python main.py check` before a release.
"""

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

HERE = Path(__file__).resolve().parent
PACK_FILE = HERE / "pack.md"
PRICES = HERE / "prices.json"
CASES = HERE / "cases.jsonl"
NOTE = HERE / "HANDOVER.md"
PASSAGE_ID = r"[A-Z]+-\d{2}"
PREFIX = "ACME_DESK_"
# The regression set of step 8.7 is the release bar: at least this many cases.
MIN_CASES = 100
# The handover note's sections, in this order (as course 1's step 6.8).
SECTIONS = ["What the assistant does", "Run it", "Configure it", "Operate it", "Known limits"]
Provider = Literal["anthropic", "openai"]


class Limits(BaseSettings):
    """Step 8.6's settings, every limit in one place, read from variables that start with ACME_DESK_. Given."""

    model_config = SettingsConfigDict(env_prefix=PREFIX, extra="forbid", frozen=True, env_parse_none_str="none")

    provider: Provider = "anthropic"
    model: str = "claude-haiku-5-5"
    fallback_provider: Provider | None = "openai"
    fallback_model: str = "gpt-6.2-sol"
    deadline_seconds: float = 8.0
    least_seconds: float = 1.0
    max_tokens: int = 300
    least_tokens: int = 100
    input_tokens_estimate: int = 1000
    budget_per_call: Decimal = Decimal("0.01")
    budget_per_guest_per_day: Decimal = Decimal("0.05")
    budget_per_day: Decimal = Decimal("5")
    cache_key: str = "acme-riverside-front-desk"
    batch_max_polls: int = 20


class Price(BaseModel):
    """What one model charges per million tokens (step 6.2). Given."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal


def load_prices(path: Path = PRICES) -> dict[str, Price]:
    """The price list by "<provider>/<model>" (step 6.2). Given."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {name: Price.model_validate(price) for name, price in data["per_million_tokens"].items()}


@dataclass(frozen=True)
class Passage:
    """One citable piece of the pack."""

    id: str
    title: str
    text: str


def load_pack(path: Path = PACK_FILE) -> dict[str, Passage]:
    """Step 8.1's pack, by id: a broken pack is a ValueError that says what is wrong. Given."""
    passages: dict[str, Passage] = {}
    current: tuple[str, str] | None = None
    lines: list[str] = []

    def finish() -> None:
        if current is None:
            return
        text = " ".join(lines).strip()
        if not text:
            raise ValueError(f"passage {current[0]} has no text")
        passages[current[0]] = Passage(current[0], current[1], text)

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("## "):
            finish()
            passage_id, _, title = (part.strip() for part in line[3:].partition("|"))
            if not re.fullmatch(PASSAGE_ID, passage_id):
                raise ValueError(f"passage id {passage_id!r} is not capital letters, a hyphen and two digits")
            if passage_id in passages:
                raise ValueError(f"passage id {passage_id} is used twice")
            current, lines = (passage_id, title), []
        elif current is not None and line:
            lines.append(line)
    finish()
    return passages


def count_cases(path: Path = CASES) -> int:
    """How many cases the regression set holds, each a line of JSON with an id; a line that is not one is a
    ValueError. Given."""
    count = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                json.loads(line)["id"]
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError(f"line {number} is not a case") from error
            count += 1
    return count


def preflight(limits: Limits, prices: dict[str, Price], pack: Path = PACK_FILE, cases: Path = CASES) -> list[str]:
    """Every reason not to start the assistant, in words that say what to fix, in this order:

    - the pack does not load: f"the pack does not load: {<the ValueError's words>}";
    - f"no price for {provider}/{model}" for the primary and then for the fallback (when there is one);
    - "the fallback is the same as the primary" when both provider and model are the same;
    - "the deadline leaves no time for a call" when deadline_seconds is not above least_seconds;
    - "max_tokens is below least_tokens";
    - "the budgets are not in order: per call, per guest per day, per day" unless each is at most the next;
    - the regression set: f"the regression set does not load: {<the ValueError's words>}", or
      f"the regression set holds {<n>} cases, fewer than {MIN_CASES}".

    An empty list means the assistant may start.
    """
    problems: list[str] = []
    try:
        load_pack(pack)
    except ValueError as error:
        problems.append(f"the pack does not load: {error}")
    chosen = [(limits.provider, limits.model)]
    if limits.fallback_provider is not None:
        chosen.append((limits.fallback_provider, limits.fallback_model))
    for provider, model in chosen:
        if f"{provider}/{model}" not in prices:
            problems.append(f"no price for {provider}/{model}")
    if len(chosen) == 2 and chosen[0] == chosen[1]:
        problems.append("the fallback is the same as the primary")
    if limits.deadline_seconds <= limits.least_seconds:
        problems.append("the deadline leaves no time for a call")
    if limits.max_tokens < limits.least_tokens:
        problems.append("max_tokens is below least_tokens")
    if not limits.budget_per_call <= limits.budget_per_guest_per_day <= limits.budget_per_day:
        problems.append("the budgets are not in order: per call, per guest per day, per day")
    try:
        count = count_cases(cases)
    except ValueError as error:
        problems.append(f"the regression set does not load: {error}")
    else:
        if count < MIN_CASES:
            problems.append(f"the regression set holds {count} cases, fewer than {MIN_CASES}")
    return problems


def setting_lines() -> dict[str, str]:
    """Each setting of Limits as the note's "Configure it" table names it: its variable, such as
    ACME_DESK_DEADLINE_SECONDS, and its default as the code has it (None as "none"). Given."""
    lines: dict[str, str] = {}
    for name, info in Limits.model_fields.items():
        default = "none" if info.default is None else str(info.default)
        lines[f"{PREFIX}{name.upper()}"] = default
    return lines


def sections(note: str) -> dict[str, str]:
    """The note's `## ` sections by heading, in order, each with its text. Given."""
    found: dict[str, str] = {}
    for block in note.split("\n## ")[1:]:
        heading, _, body = block.partition("\n")
        found[heading.strip()] = body.strip()
    return found


def headings(note: str) -> list[str]:
    """The note's `## ` headings, every one, in order: a heading used twice is here twice, where sections keeps one.
    Given."""
    return [block.partition("\n")[0].strip() for block in note.split("\n## ")[1:]]


def note_problems(note: str) -> list[str]:
    """Every way the handover note is out of step with the code, in this order:

    - "the sections are not <SECTIONS, joined by ", ">" when its headings(...) are not exactly SECTIONS, in order,
      each once;
    - for each variable of the "Configure it" table with more than one row, once, in the order first used:
      f"{<variable>} is in the note more than once";
    - for each setting of setting_lines(), in its order, missing from "Configure it": f"{<variable>} is not in
      the note"; named with another default: f"{<variable>}: the note says {<the note's default>}, the code says
      {<the code's default>}". The table row is "| `<variable>` | `<default>` | <what it is> |";
    - for each variable starting ACME_DESK_ in the note's table that the code does not have: f"{<variable>} is in the
      note but not in the settings".
    """
    problems: list[str] = []
    found = sections(note)
    if headings(note) != SECTIONS:
        problems.append(f"the sections are not {', '.join(SECTIONS)}")
    table = re.findall(rf"^\| `({PREFIX}[A-Z_]+)` \| `([^`]*)` \|", found.get("Configure it", ""), re.MULTILINE)
    uses = Counter(variable for variable, _ in table)
    problems += [f"{variable} is in the note more than once" for variable in uses if uses[variable] > 1]
    rows = dict(table)
    code = setting_lines()
    for variable, default in code.items():
        if variable not in rows:
            problems.append(f"{variable} is not in the note")
        elif rows[variable] != default:
            problems.append(f"{variable}: the note says {rows[variable]}, the code says {default}")
    for variable in rows:
        if variable not in code:
            problems.append(f"{variable} is in the note but not in the settings")
    return problems


def check() -> int:
    """`python main.py check`: the settings as the service reads them, every problem printed, and 1 when there is
    one, so a release script stops on it. Given."""
    try:
        limits = Limits()
    except ValidationError as error:
        names = ", ".join(PREFIX + str(problem["loc"][0]).upper() for problem in error.errors() if problem["loc"])
        print(f"problem: a setting is not valid: {names}")
        return 1
    problems = preflight(limits, load_prices()) + note_problems(NOTE.read_text(encoding="utf-8"))
    for problem in problems:
        print(f"problem: {problem}")
    if not problems:
        print("ready to start")
    return 1 if problems else 0


if __name__ == "__main__":
    if sys.argv[1:] != ["check"]:
        print("Run it as: python main.py check")
        sys.exit(2)
    sys.exit(check())
