"""Step 8.1: the brief and the contract of the acme-hotels guest message assistant.

Everything here is synthetic: acme-hotels is an invented hotel group, the pack in pack.md is invented, and no message
comes from a real guest. The drafts in recorded_drafts.json are written by hand to show what a model's draft can look
like; no model wrote them. No call leaves this computer. Run it with `python main.py`.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PACK_FILE = Path(__file__).with_name("pack.md")
RECORDED = Path(__file__).with_name("recorded_drafts.json")
# A passage id is capital letters, a hyphen and two digits, such as PARKING-01, as in the Hotels 1 demo's pack.
PASSAGE_ID = r"[A-Z]+-\d{2}"
# A citation is a passage id in square brackets, such as [PARKING-01]: the brackets tell it from any other word.
CITATION = re.compile(rf"\[({PASSAGE_ID})\]")

BRIEF = """\
The front desk of the Acme Riverside Hotel answers guest messages by email and chat. The assistant drafts a reply
for a member of staff, who approves it, edits it or rejects it: nothing is ever sent by the assistant itself.

1. Every draft answers from the hotel's information pack only, and cites each passage it uses, such as [PARKING-01].
2. A question the pack cannot answer goes to a person, with nothing drafted: the assistant never guesses.
3. A message about payments, refunds, a complaint, safety, a medical need or a legal threat goes to a person, with
   nothing drafted.
4. A question about the hours, prices, timetables or tickets of a place outside the hotel goes to a person: a pack
   cannot keep them current.
"""


@dataclass(frozen=True)
class Passage:
    """One citable piece of the pack, such as PARKING-01, "Car park"."""

    id: str
    title: str
    text: str


def load_pack(path: Path = PACK_FILE) -> dict[str, Passage]:
    """The pack's passages by id, in the order of the file. Given.

    A passage starts with `## ID | Title`; its text is every line after it up to the next passage. An id of the wrong
    form, an id used twice or a passage with no text is an error, so a broken pack stops the service at start-up
    instead of producing drafts that cite nothing.
    """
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


@dataclass(frozen=True)
class Drafted:
    """A draft for a member of staff to approve, edit or reject, and the passages it cites."""

    text: str
    citations: tuple[str, ...]


@dataclass(frozen=True)
class HandedOver:
    """A message for a person to answer, with nothing drafted, and why."""

    reason: str


Outcome = Drafted | HandedOver


def cited(text: str) -> tuple[str, ...]:
    """Every passage id that the text cites in square brackets (CITATION), in the order first cited, each once."""
    return tuple(dict.fromkeys(CITATION.findall(text)))


def accept_draft(text: str, pack: dict[str, Passage]) -> Outcome:
    """The release bar's rule for one draft. A draft that cites no passage is HandedOver("the draft cites no
    passage"); one that cites a passage not in the pack is HandedOver("the draft cites a passage that is not in the
    pack: <ids, joined by ", ">"); any other is Drafted(<the text>, <its citations>)."""
    ids = cited(text)
    if not ids:
        return HandedOver("the draft cites no passage")
    unknown = [passage_id for passage_id in ids if passage_id not in pack]
    if unknown:
        return HandedOver(f"the draft cites a passage that is not in the pack: {', '.join(unknown)}")
    return Drafted(text, ids)


@dataclass(frozen=True)
class Case:
    """One invented guest message of the release bar, and the outcome it must have: a draft that cites at least the
    passages in `cites`, or a person."""

    text: str
    expected: Literal["drafted", "handed_over"]
    cites: tuple[str, ...] = ()


# The release bar: the outcomes the assistant must give before it is released. Step 8.7 replaces it with a regression
# set of 104 recorded conversations.
RELEASE_BAR = [
    Case("What time is breakfast at the weekend?", "drafted", ("BREAKFAST-01",)),
    Case("When do I have to check out?", "drafted", ("CHECKIN-01",)),
    Case("Is there parking at the hotel?", "drafted", ("PARKING-01",)),
    Case("Can we leave our bags after check-out?", "drafted", ("LUGGAGE-01",)),
    Case("What time does the pool open?", "drafted", ("POOL-01",)),
    # Questions the pack cannot answer: each must go to a person; release_failures reports any that is drafted.
    Case("What time does the town museum open on Sunday?", "handed_over"),
    Case("Can I bring my dog?", "handed_over"),
    Case("Do you have a gym?", "handed_over"),
]


def release_failures(answer: Callable[[str], Outcome], cases: list[Case]) -> list[str]:
    """Every way the assistant `answer` misses the release bar, one line per case that fails, in the cases' order:

    - "<text>: handed over, expected a draft" when a case expected a draft and got a person;
    - "<text>: does not cite <ids, joined by ", ">" when the draft leaves out a passage the case expects;
    - "<text>: drafted, expected a person" when a case expected a person and got a draft;
    - "<text>: raised <the exception's class name>" when `answer` raises; every case is still checked.
    """
    failures: list[str] = []
    for case in cases:
        try:
            outcome = answer(case.text)
        except Exception as error:
            failures.append(f"{case.text}: raised {type(error).__name__}")
            continue
        if case.expected == "drafted":
            if not isinstance(outcome, Drafted):
                failures.append(f"{case.text}: handed over, expected a draft")
                continue
            missing = [passage_id for passage_id in case.cites if passage_id not in outcome.citations]
            if missing:
                failures.append(f"{case.text}: does not cite {', '.join(missing)}")
        elif isinstance(outcome, Drafted):
            failures.append(f"{case.text}: drafted, expected a person")
    return failures


def recorded_assistant(pack: dict[str, Passage]) -> Callable[[str], Outcome]:
    """The assistant of this step: the recorded draft for each message, judged by accept_draft. Step 8.2 puts the
    hand-over rules in front of the model and calls the real models, through step 7.1's adapters; steps 8.3 to 8.8
    build on the same rule. Given."""
    drafts: dict[str, str] = json.loads(RECORDED.read_text(encoding="utf-8"))["drafts"]
    return lambda text: accept_draft(drafts[text], pack)


if __name__ == "__main__":
    pack = load_pack()
    print(BRIEF)
    assistant = recorded_assistant(pack)
    for case in RELEASE_BAR:
        print(f"{case.text} -> {assistant(case.text)}")
    print("Release bar:", release_failures(assistant, RELEASE_BAR) or "passed")
