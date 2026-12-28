"""Tests for step 8.6. Both providers are played by invented recorded replies (recorded.json) on the async clients,
priced with invented prices (prices.json): no network, no key, no cost."""

import asyncio
import json
from decimal import Decimal

import pytest

from main import (
    DAY,
    TURN,
    HandedOver,
    Limits,
    Reply,
    Spend,
    Tokens,
    draft_within,
    keeping,
    load_pack,
    recorded_service,
)

LOOK_UP = keeping(load_pack())
GUEST = "guest_acme_ada"
ANSWERS = ["look_up", "parking"]
OPENAI_ANSWERS = ["openai_look_up", "openai_parking"]


def draft(service, guest=GUEST):
    return asyncio.run(draft_within(service, guest, DAY, TURN, LOOK_UP))


def sent_max_tokens(request):
    body = json.loads(request.content)
    return body.get("max_tokens", body.get("max_output_tokens"))


def spent_already(service, amount, guest=GUEST):
    service.ledger.append(Spend(guest, DAY, Decimal(amount), "claude-haiku-5-5", ("req_acme_earlier",)))


# The primary answers.


def test_a_draft_is_paid_for_from_its_usage_and_written_in_the_ledger():
    service, to_anthropic, to_openai = recorded_service(ANSWERS, [])
    reply = draft(service)
    assert isinstance(reply, Reply) and reply.provider == "anthropic" and to_openai == []
    # Invented prices per million: fresh 2, cache write 2.5, cache read 0.2, output 10. Both requests of the round.
    assert service.ledger == [
        Spend(GUEST, DAY, Decimal("0.00271"), "claude-haiku-5-5", ("req_acme_m8_301", "req_acme_m8_302"))
    ]
    assert [sent_max_tokens(request) for request in to_anthropic] == [300, 300]


def test_every_limit_comes_from_the_settings(monkeypatch):
    monkeypatch.setenv("ACME_DESK_MAX_TOKENS", "200")
    monkeypatch.setenv("ACME_DESK_CACHE_KEY", "acme-riverside-test")
    service, to_anthropic, _ = recorded_service(ANSWERS, [], Limits())
    draft(service)
    assert [sent_max_tokens(request) for request in to_anthropic] == [200, 200]
    service, _, to_openai = recorded_service(["overloaded"], OPENAI_ANSWERS, Limits())
    draft(service)
    assert json.loads(to_openai[0].content)["prompt_cache_key"] == "acme-riverside-test"


def test_the_instructions_are_marked_for_the_cache():
    service, to_anthropic, _ = recorded_service(ANSWERS, [])
    draft(service)
    system = json.loads(to_anthropic[0].content)["system"]
    assert system[-1]["cache_control"] == {"type": "ephemeral"}


def test_a_reply_is_priced_by_the_model_it_names():
    # The hotel asks for a dearer model; the recorded reply names the cheaper one, and is priced as that one.
    limits = Limits(model="claude-sonnet-5-6", budget_per_call=Decimal("0.05"))
    service, _, _ = recorded_service(ANSWERS, [], limits)
    draft(service)
    assert service.ledger[0].model == "claude-haiku-5-5" and service.ledger[0].cost == Decimal("0.00271")


def test_one_log_line_per_round_with_no_guest_text():
    service, _, _ = recorded_service(ANSWERS, [])
    draft(service)
    assert len(service.log) == 1 and service.log[0]["outcome"] == "drafted"
    assert "parking" not in json.dumps(service.log).lower()


# Budgets.


def test_a_guest_whose_budget_cannot_pay_for_a_useful_reply_goes_to_a_person_before_any_call():
    service, to_anthropic, to_openai = recorded_service(ANSWERS, OPENAI_ANSWERS)
    spent_already(service, "0.049")
    assert draft(service) == HandedOver("the guest budget cannot pay for a reply")
    assert to_anthropic == [] and to_openai == []


def test_the_days_budget_counts_every_guest():
    service, to_anthropic, _ = recorded_service(ANSWERS, [])
    for number in range(100):
        spent_already(service, "0.05", guest=f"guest_acme_{number:03d}")
    assert draft(service) == HandedOver("the day budget cannot pay for a reply") and to_anthropic == []


def test_a_tight_budget_shortens_the_reply_before_it_refuses():
    service, to_anthropic, _ = recorded_service(ANSWERS, [])
    spent_already(service, "0.0446")  # 0.0054 left: the input is paid first, then two replies of 145 tokens
    assert isinstance(draft(service), Reply)
    assert [sent_max_tokens(request) for request in to_anthropic] == [145, 145]


# The fallback, inside the same limits.


def test_an_overloaded_primary_falls_back_and_the_log_shows_both_calls():
    service, to_anthropic, to_openai = recorded_service(["overloaded"], OPENAI_ANSWERS)
    reply = draft(service)
    assert isinstance(reply, Reply) and reply.provider == "openai" and len(to_anthropic) == 1
    assert [line["outcome"] for line in service.log] == ["failed", "drafted"]
    assert service.ledger[0].model == "gpt-6.2-sol" and service.ledger[0].cost == Decimal("0.00512")


def test_the_fallback_is_sized_against_the_budget_at_its_own_price():
    service, _, to_openai = recorded_service(["overloaded"], OPENAI_ANSWERS)
    spent_already(service, "0.0409")  # 0.0091 left: 300 tokens on the primary, but only 128 on the dearer fallback
    assert isinstance(draft(service), Reply)
    assert [sent_max_tokens(request) for request in to_openai] == [128, 128]
    worst_case = Decimal(1000) * 5 / 1_000_000 + 2 * 128 * Decimal(16) / 1_000_000
    assert worst_case <= Decimal("0.0091")


def test_a_fallback_the_budget_cannot_pay_for_is_never_called():
    service, _, to_openai = recorded_service(["overloaded"], OPENAI_ANSWERS)
    spent_already(service, "0.0426")  # 0.0074 left: enough for the primary, too little for the fallback
    assert draft(service) == HandedOver("the guest budget cannot pay for a reply") and to_openai == []


def test_no_fallback_when_the_deadline_has_too_little_left():
    service, _, to_openai = recorded_service(["slow_overloaded"], OPENAI_ANSWERS)
    assert draft(service) == HandedOver("too little time is left for an answer") and to_openai == []


def test_no_fallback_on_a_refusal():
    service, _, to_openai = recorded_service(["refused"], OPENAI_ANSWERS)
    assert draft(service) == HandedOver("the model could not answer: refused") and to_openai == []


def test_a_failing_fallback_hands_the_message_over():
    service, _, _ = recorded_service(["overloaded"], ["openai_down"])
    try:
        outcome = draft(service)
    except Exception as error:
        pytest.fail(f"{type(error).__name__} stopped the assistant")
    assert outcome == HandedOver("neither model could answer: unavailable") and len(service.log) == 2


def test_no_fallback_when_none_is_set(monkeypatch):
    monkeypatch.setenv("ACME_DESK_FALLBACK_PROVIDER", "none")
    service, _, to_openai = recorded_service(["overloaded"], OPENAI_ANSWERS, Limits())
    assert draft(service) == HandedOver("the model could not answer: unavailable") and to_openai == []


# The deadline.


def test_a_call_that_runs_past_the_deadline_is_stopped_and_not_retried_elsewhere():
    limits = Limits(deadline_seconds=0.2, least_seconds=0.05)
    service, _, to_openai = recorded_service(["hanging"], OPENAI_ANSWERS, limits)
    assert draft(service) == HandedOver("the deadline passed") and to_openai == []
    assert service.log[0]["outcome"] == "timed_out" and service.ledger == []


# What was really spent, and what is held while a call runs.


def test_a_round_that_fails_half_way_still_records_what_its_first_request_cost():
    service, _, _ = recorded_service(["look_up", "overloaded"], OPENAI_ANSWERS)
    reply = draft(service)
    assert isinstance(reply, Reply) and reply.provider == "openai"
    # The look-up's request came back and is paid for, though the round then failed; then the fallback's round.
    assert service.ledger == [
        Spend(GUEST, DAY, Decimal("0.00135"), "claude-haiku-5-5", ("req_acme_m8_301",)),
        Spend(GUEST, DAY, Decimal("0.00512"), "gpt-6.2-sol", ("req_acme_m8_307", "req_acme_m8_308")),
    ]


def test_what_the_primary_paid_comes_off_the_call_budget_before_the_fallback_is_sized():
    service, _, to_openai = recorded_service(["look_up", "overloaded"], OPENAI_ANSWERS)
    assert isinstance(draft(service), Reply)
    # The primary's look-up paid 0.00135 of the call's 0.01, so the fallback plans with 0.00865 at its own price: two
    # replies of 114 tokens, not the 156 a whole 0.01 would allow.
    assert [sent_max_tokens(request) for request in to_openai] == [114, 114]
    worst_case = Decimal(1000) * 5 / 1_000_000 + 2 * 114 * Decimal(16) / 1_000_000
    assert Decimal("0.00135") + worst_case <= Decimal("0.01")


def test_two_drafts_at_the_same_moment_cannot_both_spend_what_is_left():
    service, _, to_openai = recorded_service(ANSWERS, [])
    spent_already(service, "0.04")  # 0.01 left: one round planned at 300 tokens holds 0.0085 of it

    async def both():
        return await asyncio.gather(
            draft_within(service, GUEST, DAY, TURN, LOOK_UP),
            draft_within(service, GUEST, DAY, TURN, LOOK_UP),
            return_exceptions=True,
        )

    first, second = asyncio.run(both())
    assert isinstance(first, Reply)
    assert second == HandedOver("the guest budget cannot pay for a reply") and to_openai == []
    # The hold is gone once the call ends: the ledger holds what was spent before, and the round's real cost.
    assert [item.cost for item in service.ledger] == [Decimal("0.04"), Decimal("0.00271")]


def test_a_draft_takes_out_its_own_hold_never_an_equal_one_from_another_draft():
    # Two drafts for one guest at the same moment plan the same reply length, so their holds are equal Spends. A desk
    # of the test's own lets each call end only when the test says, and reads the ledger as each call ends.
    service, _, _ = recorded_service([], [])
    calls: list[asyncio.Event] = []
    ledger_at_end: list[list[Spend]] = []

    class HeldDesk:
        async def draft_with_tool(self, model, turn, look_up, max_tokens, paid):
            ends = asyncio.Event()
            calls.append(ends)
            await ends.wait()
            ledger_at_end.append(list(service.ledger))
            return Reply("Yes, the hotel has a car park [PARKING-01].", "anthropic", model, (), Tokens(output=10))

    service.desks["anthropic"] = HeldDesk()

    async def both():
        drafts = [asyncio.create_task(draft_within(service, GUEST, DAY, TURN, LOOK_UP)) for _ in range(2)]
        for _ in range(100):
            if len(calls) == 2 or any(task.done() for task in drafts):
                break
            await asyncio.sleep(0)
        assert len(calls) == 2, "both drafts should be waiting on their calls at the same moment"
        assert service.ledger[0] == service.ledger[1], "the two holds should be equal Spends"
        calls[0].set()
        done, _ = await asyncio.wait(drafts, return_when=asyncio.FIRST_COMPLETED)
        assert len(done) == 1
        calls[1].set()
        return await asyncio.gather(*drafts)

    first, second = asyncio.run(both())
    assert isinstance(first, Reply) and isinstance(second, Reply)
    hold = Spend(GUEST, DAY, Decimal("0.0085"), "claude-haiku-5-5", ())
    # While the second call runs, its own hold is still in the ledger: the first draft took out only its own.
    assert ledger_at_end == [[hold, hold], [hold]]
    assert service.ledger == []
