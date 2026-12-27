"""Tests for step 6.3. The model is played by recorded replies (recorded.json), and the prices and budgets are
invented: no network, no key, no cost.

With the invented prices, Sonnet costs 6 credits per million input tokens, 7.5 per million written to the cache and 30
per million output tokens, and Haiku 2, 2.5 and 10. A plan prices the input at the higher of the first two, so a request
of 100 input tokens is budgeted at 0.00075 credits for Sonnet before any output.
"""

import json
from datetime import date
from decimal import Decimal

import pytest

from main import (
    CHEAPER,
    LEAST_TOKENS,
    MAX_TOKENS,
    PRIMARY,
    REASONS,
    Budgets,
    Call,
    CutShort,
    NoDraft,
    Refused,
    Spend,
    affordable_tokens,
    draft_within,
    left_for,
    load_prices,
    plan_call,
    recorded_client,
)

PRICES = load_prices()
BUDGETS = Budgets()
TODAY = date(2027, 1, 15)
YESTERDAY = date(2027, 1, 14)
GUEST = "guest-0007"


def spent_by(guest: str, amount: str, day: date = TODAY) -> list[Spend]:
    return [Spend(guest, day, Decimal(amount))]


# left_for: the least of three limits.


def test_with_nothing_spent_the_call_budget_is_the_limit():
    assert left_for([], GUEST, TODAY, BUDGETS) == (Decimal("0.012"), "call")


def test_the_guests_own_spending_today_counts():
    assert left_for(spent_by(GUEST, "0.025"), GUEST, TODAY, BUDGETS) == (Decimal("0.005"), "guest")


def test_other_guests_and_other_days_do_not_count_against_this_guest():
    spent = spent_by("guest-0001", "0.025") + spent_by(GUEST, "0.029", YESTERDAY)
    assert left_for(spent, GUEST, TODAY, BUDGETS) == (Decimal("0.012"), "call")


def test_the_hotels_spending_yesterday_does_not_count_today():
    assert left_for(spent_by("guest-0001", "0.995", YESTERDAY), GUEST, TODAY, BUDGETS) == (Decimal("0.012"), "call")


def test_the_hotels_spending_today_counts_for_everyone():
    spent = spent_by("guest-0001", "0.995")
    assert left_for(spent, GUEST, TODAY, BUDGETS) == (Decimal("0.005"), "day")


def test_what_is_left_is_never_below_zero():
    assert left_for(spent_by(GUEST, "0.05"), GUEST, TODAY, BUDGETS) == (Decimal(0), "guest")


# affordable_tokens: input first, then whole output tokens.


@pytest.mark.parametrize(
    ("left", "model", "tokens"),
    [
        ("0.012", PRIMARY, 375),  # (0.012 - 0.00075) / 0.00003
        ("0.005", PRIMARY, 141),  # (0.005 - 0.00075) / 0.00003 = 141.67, rounded down
        ("0.002", PRIMARY, 41),
        ("0.002", CHEAPER, 175),  # (0.002 - 0.00025) / 0.00001
        ("0.00075", PRIMARY, 0),  # the input alone uses it all
        ("0.0001", PRIMARY, 0),  # not even the input
    ],
)
def test_affordable_tokens_pays_for_the_input_then_rounds_the_output_down(left, model, tokens):
    assert affordable_tokens(Decimal(left), 100, PRICES.of(model)) == tokens


# plan_call: full, shorter, cheaper, or refused.


def test_a_full_budget_gets_the_better_model_and_the_full_reply():
    assert plan_call([], GUEST, TODAY, 100, BUDGETS, PRICES) == Call(PRIMARY, MAX_TOKENS)


def test_a_tight_budget_first_shortens_the_reply():
    assert plan_call(spent_by(GUEST, "0.025"), GUEST, TODAY, 100, BUDGETS, PRICES) == Call(PRIMARY, 141)


def test_a_tighter_budget_switches_to_the_cheaper_model():
    assert plan_call(spent_by(GUEST, "0.028"), GUEST, TODAY, 100, BUDGETS, PRICES) == Call(CHEAPER, 175)


def test_a_budget_that_cannot_pay_for_a_useful_reply_refuses_and_says_which():
    assert plan_call(spent_by(GUEST, "0.0295"), GUEST, TODAY, 100, BUDGETS, PRICES) == Refused(REASONS["guest"])
    spent = spent_by("guest-0001", "0.9997")
    assert plan_call(spent, GUEST, TODAY, 100, BUDGETS, PRICES) == Refused(REASONS["day"])
    tiny = Budgets(per_call=Decimal("0.0005"))
    assert plan_call([], GUEST, TODAY, 100, tiny, PRICES) == Refused(REASONS["call"])


def test_the_shortest_useful_reply_is_allowed_and_one_token_less_is_not():
    # Haiku: 100 input tokens are budgeted at 0.00025, and LEAST_TOKENS output tokens cost 0.001.
    exactly = Budgets(per_call=Decimal("0.00125"))
    assert plan_call([], GUEST, TODAY, 100, exactly, PRICES) == Call(CHEAPER, LEAST_TOKENS)
    short = Budgets(per_call=Decimal("0.00124"))
    assert isinstance(plan_call([], GUEST, TODAY, 100, short, PRICES), Refused)


def test_a_bigger_request_leaves_less_for_the_reply():
    # 400 input tokens are budgeted at 0.003 for Sonnet, leaving 66 output tokens, too few; Haiku pays for it all.
    assert plan_call(spent_by(GUEST, "0.025"), GUEST, TODAY, 400, BUDGETS, PRICES) == Call(CHEAPER, MAX_TOKENS)


# draft_within: decided before the call, recorded after it.


def test_a_call_the_budget_allows_sends_the_chosen_model_and_max_tokens_and_records_its_cost():
    client, sent = recorded_client("answered_by_sonnet")
    spent = spent_by(GUEST, "0.025")
    assert draft_within(client, spent, GUEST, TODAY, "Hello", 100, BUDGETS, PRICES).startswith("Hello")  # type: ignore[union-attr]
    body = json.loads(sent[0].content)
    assert (body["model"], body["max_tokens"]) == (PRIMARY, 141)
    # 100 * 6 + 40 * 30 credits per million.
    assert spent[-1] == Spend(GUEST, TODAY, Decimal("0.0018"))


def test_a_refused_call_sends_nothing_and_records_nothing():
    client, sent = recorded_client("answered_by_sonnet")
    spent = spent_by(GUEST, "0.0295")
    assert draft_within(client, spent, GUEST, TODAY, "Hello", 100, BUDGETS, PRICES) == Refused(REASONS["guest"])
    assert sent == [] and len(spent) == 1


def test_the_cost_recorded_is_the_reply_s_own_at_the_model_that_answered():
    client, _ = recorded_client("answered_by_haiku")
    spent = spent_by(GUEST, "0.028")
    draft_within(client, spent, GUEST, TODAY, "Hello", 100, BUDGETS, PRICES)
    assert spent[-1].cost == Decimal("0.0006")  # 100 * 2 + 40 * 10 credits per million


def test_a_shortened_reply_that_was_cut_off_says_so_and_is_still_paid_for():
    client, _ = recorded_client("cut_short")
    spent = spent_by(GUEST, "0.025")
    result = draft_within(client, spent, GUEST, TODAY, "Hello", 100, BUDGETS, PRICES)
    assert result == CutShort("Hello, breakfast on Sunday starts at 7:30, and the spa")
    assert spent[-1] == Spend(GUEST, TODAY, Decimal("0.00498"))  # 100 * 6 + 146 * 30 credits per million


def test_a_reply_that_is_not_a_draft_is_never_passed_off_as_one_and_is_still_paid_for():
    client, _ = recorded_client("refused_reply")
    spent: list[Spend] = []
    assert draft_within(client, spent, GUEST, TODAY, "Hello", 100, BUDGETS, PRICES) == NoDraft(
        "the reply is not a draft: refusal"
    )
    assert spent == [Spend(GUEST, TODAY, Decimal("0.00075"))]  # 100 * 6 + 5 * 30 credits per million


def test_a_reply_is_priced_by_the_model_it_names_not_the_one_in_the_plan():
    client, sent = recorded_client("answered_by_haiku")
    spent: list[Spend] = []
    draft_within(client, spent, GUEST, TODAY, "Hello", 100, BUDGETS, PRICES)
    assert json.loads(sent[0].content)["model"] == PRIMARY
    assert spent[-1].cost == Decimal("0.0006")  # Haiku's prices, as the reply says Haiku answered
