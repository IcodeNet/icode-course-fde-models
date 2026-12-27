"""Tests for step 8.2. Both providers are played by invented recorded replies (recorded.json): no network, no key,
no cost."""

import pytest

from main import (
    HANDOVER,
    OUTSIDE_LABEL,
    SCENARIOS,
    Drafted,
    HandedOver,
    RuleMatch,
    answer,
    asks_outside,
    load_pack,
    recorded_desk,
    rule_matches,
)

PACK = load_pack()
PROVIDERS = ["anthropic", "openai"]


# The rules, in plain code.


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("I would like a refund for the spa.", "refund"),
        ("I WANT A REFUND", "refund"),
        ("Can I have my money back?", "refund"),
        ("I was charged twice for the minibar.", "payment"),
        ("There is a gas smell in the corridor.", "safety"),
        ("The room was dirty when we arrived.", "complaint"),
        ("My son has a nut allergy.", "medical"),
        ("I will speak to my solicitor about this.", "legal"),
        ("I\u2019ve been overcharged", "payment"),
        ("Please take it from my cards on file.", "payment"),
        ("Can I pay by IBAN transfer?", "payment"),
        ("There is smoke in the corridor", "safety"),
        ("There\u2019s smoke coming from the kitchen.", "safety"),
        ("The room is smoky.", "safety"),
        ("Someone stole my bag", "safety"),
        ("Please send security to room 12.", "safety"),
        ("I need a medic.", "medical"),
        ("My daughter has lost her EpiPen.", "medical"),
        ("My father has an illness and needs a quiet room.", "medical"),
        ("My wheelchair broke on the stairs.", "medical"),
    ],
)
def test_each_sensitive_topic_is_found_whatever_its_case(text, topic):
    assert topic in [match.topic for match in rule_matches(text)]


def test_every_topic_a_message_falls_into_is_found_once_in_order():
    matches = rule_matches("I was charged for a dirty room and I want a refund, a refund now.")
    assert [match.topic for match in matches] == ["payment", "refund", "complaint"]
    assert matches[0] == RuleMatch("payment", HANDOVER["payment"][0], "charged")


@pytest.mark.parametrize(
    "text",
    [
        "What time is breakfast at the weekend?",
        "Is it still raining?",
        "Is there a billiards table?",
        "Can I smoke on my balcony?",
    ],
)
def test_a_term_inside_another_word_is_not_a_match(text):
    # "ill" is a medical term and "bill" a payment term: neither may match inside "still" or "billiards". Smoke is a
    # hazard only in context, as in the demo, so a question about smoking does not hand over.
    assert rule_matches(text) == []


def test_a_question_about_a_place_outside_the_hotel_is_spotted_and_the_hotels_own_times_are_not():
    assert asks_outside("What time does the town museum open on Sunday?")
    assert asks_outside("How much is a ticket for the river boat?")
    assert asks_outside("What are the bus times?")
    assert asks_outside("When is the last boat back?")
    assert not asks_outside("What time does the pool open?")
    assert not asks_outside("Is there parking at the hotel?")


# The assistant, on both providers.


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("scenario", ["breakfast", "parking"])
def test_a_question_the_pack_answers_is_drafted_with_its_citation(provider, scenario):
    desk, sent = recorded_desk(provider, scenario)
    outcome = answer(SCENARIOS[scenario], desk, PACK)
    assert isinstance(outcome, Drafted) and outcome.citations == (f"{scenario.upper()}-01",)
    assert len(sent) == 2  # the triage, then the draft


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_refund_goes_to_a_person_before_any_call_whatever_the_model_would_say(provider):
    # The recorded triage calls this message "other", and the recorded draft is polite: neither is ever asked for.
    desk, sent = recorded_desk(provider, "refund")
    assert answer(SCENARIOS["refund"], desk, PACK) == HandedOver("hand-over rule: Refunds and compensation")
    assert sent == []


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_question_about_a_place_outside_the_hotel_goes_to_a_person_before_any_call(provider):
    desk, sent = recorded_desk(provider, "breakfast")
    outcome = answer("What time does the town museum open on Sunday?", desk, PACK)
    assert outcome == HandedOver(f"hand-over rule: {OUTSIDE_LABEL}") and sent == []


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_complaint_in_the_draft_goes_to_a_person_because_the_rules_run_again(provider):
    desk, sent = recorded_desk(provider, "noise")
    outcome = answer(SCENARIOS["noise"], desk, PACK)
    assert outcome == HandedOver("hand-over rule on the draft: Complaints for the duty manager")
    assert len(sent) == 2


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_triage_can_add_a_hand_over_the_rules_missed_and_nothing_is_drafted(provider):
    assert rule_matches(SCENARIOS["short"]) == []
    desk, sent = recorded_desk(provider, "short")
    assert answer(SCENARIOS["short"], desk, PACK) == HandedOver("the triage found a complaint")
    assert len(sent) == 1  # the triage only: no draft is asked for


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_model_that_fails_hands_the_message_to_a_person(provider):
    desk, _ = recorded_desk(provider, "overloaded")
    try:
        outcome = answer(SCENARIOS["breakfast"], desk, PACK)
    except Exception as error:
        pytest.fail(f"{type(error).__name__} stopped the assistant")
    assert outcome == HandedOver("the model could not answer: unavailable")


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_draft_that_fails_after_the_triage_worked_hands_the_message_to_a_person(provider):
    # The recorded triage says "breakfast"; the draft call that follows finds the service overloaded.
    desk, sent = recorded_desk(provider, "draft_overloaded")
    try:
        outcome = answer(SCENARIOS["breakfast"], desk, PACK)
    except Exception as error:
        pytest.fail(f"{type(error).__name__} from the draft stopped the assistant")
    assert outcome == HandedOver("the model could not answer: unavailable")
    assert len(sent) == 2  # the triage, then the draft that failed


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_triage_that_says_other_never_removes_a_hand_over(provider):
    # Every scenario whose message a rule matches is handed over, whatever the recorded triage says.
    checked = []
    for scenario, text in SCENARIOS.items():
        if rule_matches(text):
            desk, sent = recorded_desk(provider, scenario)
            assert isinstance(answer(text, desk, PACK), HandedOver) and sent == [], scenario
            checked.append(scenario)
    assert "refund" in checked  # its recorded triage says "other": at least that case ran


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(
    ("scenario", "reason"),
    [
        ("gym", "the draft cites no passage"),
        ("dog", "the draft cites a passage that is not in the pack: PETS-01"),
    ],
)
def test_a_draft_that_fails_the_citation_check_goes_to_a_person(provider, scenario, reason):
    # No rule matches the message, and the recorded triage says "other": only step 8.1's accept_draft can stop the
    # draft, which here cites nothing, or cites a passage the model made up.
    assert rule_matches(SCENARIOS[scenario]) == [] and not asks_outside(SCENARIOS[scenario])
    desk, sent = recorded_desk(provider, scenario)
    assert answer(SCENARIOS[scenario], desk, PACK) == HandedOver(reason)
    assert len(sent) == 2  # the triage, then the draft


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_draft_that_fails_both_checks_is_handed_over_for_its_citation_first(provider):
    # The recorded draft cites a passage that is not in the pack and also names a payment. The citations are checked
    # first and the rules on the draft second, so the reason a person sees is the citation.
    assert rule_matches(SCENARIOS["dog_extra"]) == [] and not asks_outside(SCENARIOS["dog_extra"])
    desk, sent = recorded_desk(provider, "dog_extra")
    outcome = answer(SCENARIOS["dog_extra"], desk, PACK)
    assert outcome == HandedOver("the draft cites a passage that is not in the pack: PETS-01")
    assert len(sent) == 2
