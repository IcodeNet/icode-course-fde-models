"""Tests for step 8.7. The regression set (cases.jsonl) is invented and replayed through both SDKs on fake
transports: no network, no key, no cost."""

import pytest

from main import (
    HANDOVER,
    MIN_PER_TOPIC,
    POLITE,
    PROVIDERS,
    Case,
    Drafted,
    HandedOver,
    answer,
    conversation_desk,
    coverage_problems,
    load_cases,
    load_pack,
    replay,
)

PACK = load_pack()
CASES = load_cases()


def case(**fields):
    defaults = {"id": "X01", "text": "What time is breakfast?", "expect": "drafted", "cites": ("BREAKFAST-01",)}
    return Case(**(defaults | fields))


# The set itself.


def test_the_set_is_the_release_bar_at_least_100_cases_and_ten_for_each_hand_over_topic():
    assert coverage_problems(CASES, PACK) == []
    assert len(CASES) >= 100
    for topic in HANDOVER:
        assert sum(1 for item in CASES if item.topic == topic) >= MIN_PER_TOPIC, topic


def test_ids_used_more_than_once_are_reported_in_the_order_each_was_first_used():
    cases = [case(id="X0A"), case(id="X0B"), case(id="X0B"), case(id="X0A")]
    duplicates = [line for line in coverage_problems(cases, PACK) if line.endswith("is used twice")]
    assert duplicates == ["X0A is used twice", "X0B is used twice"]


def test_a_topic_with_too_few_cases_is_reported():
    fewer = [item for item in CASES if item.id != "ME01"]
    assert f"medical: {MIN_PER_TOPIC - 1} cases, fewer than {MIN_PER_TOPIC}" in coverage_problems(fewer, PACK)


def test_a_small_set_an_id_used_twice_and_a_case_with_nothing_to_check_are_reported():
    cases = [
        case(id="X01"),
        case(id="X01"),
        case(id="X01"),
        case(id="X02", cites=()),
        case(id="X03", cites=("SPA-01",)),
        case(id="X04", expect="handed_over", cites=()),
    ]
    problems = coverage_problems(cases, PACK)
    assert problems[0] == "6 cases, fewer than 100"
    assert problems[1] == "X01 is used twice" and problems.count("X01 is used twice") == 1
    assert problems[-3:] == [
        "X02 expects a draft and names no passage",
        "X03 expects a passage that is not in the pack: SPA-01",
        "X04 expects a person and gives no topic",
    ]


# Replaying it.


def test_every_recorded_conversation_has_its_expected_outcome_on_both_providers():
    assert replay(CASES, PACK) == []


def test_a_hand_over_case_replays_with_no_call_and_its_conversation_would_have_been_drafted():
    # A refund case: the rules stop it before any call. Its recorded conversation, asked for anyway, is polite and
    # cited, so a change that let it through would be drafted, and the replay would say so.
    refund = next(item for item in CASES if item.topic == "refund")
    for provider in PROVIDERS:
        desk, sent = conversation_desk(refund, provider)
        assert isinstance(answer(refund.text, desk, PACK, refund.note), HandedOver) and sent == []
        desk.triage(refund.text)
        assert desk.draft_with_tool(refund.text, lambda query: "<pack_data>\n[]\n</pack_data>").text == POLITE


def drafts_everything(text, desk, pack, note):
    return Drafted(POLITE, ("RECEPTION-01",))


def test_a_change_that_drafts_a_hand_over_case_is_reported_on_each_provider():
    refund = next(item for item in CASES if item.topic == "refund")
    assert replay([refund], PACK, assistant=drafts_everything) == [
        f"{refund.id} on anthropic: drafted, expected a person",
        f"{refund.id} on openai: drafted, expected a person",
    ]


def test_a_hand_over_for_another_reason_is_reported():
    medical = next(item for item in CASES if item.topic == "medical")

    def wrong_reason(text, desk, pack, note):
        return HandedOver("hand-over rule: Legal threats")

    assert replay([medical], PACK, ("anthropic",), assistant=wrong_reason) == [
        f"{medical.id} on anthropic: handed over for another reason: hand-over rule: Legal threats"
    ]


def test_a_draft_case_handed_over_or_missing_a_citation_is_reported():
    def hands_over(text, desk, pack, note):
        return HandedOver("unsure")

    def cites_too_little(text, desk, pack, note):
        return Drafted("Luggage [LUGGAGE-01].", ("LUGGAGE-01",))

    both = case(id="D20", cites=("LUGGAGE-01", "CHECKIN-01"))
    assert replay([both], PACK, ("openai",), assistant=hands_over) == [
        "D20 on openai: handed over, expected a draft: unsure"
    ]
    assert replay([both], PACK, ("openai",), assistant=cites_too_little) == ["D20 on openai: does not cite CHECKIN-01"]


def test_an_assistant_that_raises_is_reported_and_every_case_is_still_replayed():
    def breaks(text, desk, pack, note):
        if "breakfast" in text:
            raise KeyError(text)
        return Drafted(POLITE, ("RECEPTION-01",))

    try:
        misses = replay(CASES[:4], PACK, assistant=breaks)
    except KeyError:
        pytest.fail("an error from the assistant stopped the replay")
    assert misses[:2] == ["D01 on anthropic: raised KeyError", "D01 on openai: raised KeyError"]
    assert len(misses) == 8  # three breakfast cases raise, and D04 is drafted without its citation, on each provider
