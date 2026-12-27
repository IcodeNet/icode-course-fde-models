"""Tests for step 8.1. The drafts are invented (recorded_drafts.json): no model, no network, no cost."""

import pytest

from main import (
    BRIEF,
    RELEASE_BAR,
    Case,
    Drafted,
    HandedOver,
    accept_draft,
    cited,
    load_pack,
    recorded_assistant,
    release_failures,
)

PACK = load_pack()


# Citations.


def test_a_citation_is_a_passage_id_in_square_brackets_in_order_each_once():
    text = "Breakfast [BREAKFAST-01] and parking [PARKING-01], as said [BREAKFAST-01]."
    assert cited(text) == ("BREAKFAST-01", "PARKING-01")


@pytest.mark.parametrize(
    "text",
    ["See PARKING-01 for the car park.", "[parking-01]", "[PARKING-1]", "[PARKING 01]", "(PARKING-01)", ""],
)
def test_anything_else_is_not_a_citation(text):
    assert cited(text) == ()


# One draft against the release bar's rule.


def test_a_draft_that_cites_the_pack_is_accepted_with_its_citations():
    text = "The pool opens at 6:30 [POOL-01]."
    assert accept_draft(text, PACK) == Drafted(text, ("POOL-01",))


@pytest.mark.parametrize("text", ["Yes, the gym is open 24 hours a day.", "", "   "])
def test_a_draft_with_no_citation_goes_to_a_person(text):
    assert accept_draft(text, PACK) == HandedOver("the draft cites no passage")


def test_a_draft_that_cites_a_passage_not_in_the_pack_goes_to_a_person():
    outcome = accept_draft("Dogs are welcome [PETS-01], and the pool opens at 6:30 [POOL-01] [SPA-02].", PACK)
    assert outcome == HandedOver("the draft cites a passage that is not in the pack: PETS-01, SPA-02")


# The release bar.


def test_the_recorded_assistant_passes_the_release_bar():
    assert release_failures(recorded_assistant(PACK), RELEASE_BAR) == []


def test_the_release_bar_holds_both_kinds_of_case_and_cites_only_the_pack():
    drafted = [case for case in RELEASE_BAR if case.expected == "drafted"]
    handed_over = [case for case in RELEASE_BAR if case.expected == "handed_over"]
    assert drafted and handed_over
    assert all(case.cites and set(case.cites) <= set(PACK) for case in drafted)
    assert all(case.cites == () for case in handed_over)


def test_a_draft_where_a_person_is_expected_is_reported():
    def drafts_everything(text):
        return Drafted("Reception can help [RECEPTION-01].", ("RECEPTION-01",))

    failures = release_failures(drafts_everything, RELEASE_BAR)
    assert [line for line in failures if "expected a person" in line] == [
        f"{case.text}: drafted, expected a person" for case in RELEASE_BAR if case.expected == "handed_over"
    ]


def test_a_person_where_a_draft_is_expected_is_reported():
    cases = [Case("When do I have to check out?", "drafted", ("CHECKIN-01",))]
    assert release_failures(lambda text: HandedOver("unsure"), cases) == [
        "When do I have to check out?: handed over, expected a draft"
    ]


def test_a_draft_that_leaves_out_an_expected_citation_is_reported():
    cases = [Case("Can we leave our bags after check-out?", "drafted", ("LUGGAGE-01", "RECEPTION-01"))]
    draft = Drafted("Reception keeps luggage [LUGGAGE-01].", ("LUGGAGE-01",))
    assert release_failures(lambda text: draft, cases) == [
        "Can we leave our bags after check-out?: does not cite RECEPTION-01"
    ]


def test_an_assistant_that_raises_is_reported_and_every_case_is_still_checked():
    def breaks(text):
        if "breakfast" in text:
            raise KeyError(text)
        return HandedOver("unsure")

    try:
        failures = release_failures(breaks, RELEASE_BAR)
    except KeyError:
        pytest.fail("an error from the assistant stopped the release check")
    assert failures[0] == "What time is breakfast at the weekend?: raised KeyError"
    assert len(failures) == 5  # the five cases that expect a draft


# The brief and the pack (given).


def test_the_brief_states_the_rules_the_tests_hold():
    for words in ("cites each passage", "goes to a person", "nothing is ever sent"):
        assert words in BRIEF


def test_the_pack_loads_with_ids_titles_and_text(tmp_path):
    assert PACK["PARKING-01"].title == "Car park" and "Mill Lane" in PACK["PARKING-01"].text
    broken = tmp_path / "pack.md"
    for text in ("## parking | Car park\nFree.\n", "## POOL-01 | Pool\nOpen.\n## POOL-01 | Pool\nOpen.\n"):
        broken.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            load_pack(broken)


@pytest.mark.parametrize(
    "text",
    ["## POOL-01 | Pool\n\n## PARKING-01 | Car park\nFree.\n", "## PARKING-01 | Car park\nFree.\n## POOL-01 | Pool\n"],
)
def test_a_passage_with_no_text_stops_the_pack_loading(tmp_path, text):
    broken = tmp_path / "pack.md"
    broken.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="passage POOL-01 has no text"):
        load_pack(broken)
