"""Tests for step 7.2. Both providers are played by recorded replies (recorded.json): no network, no key, no cost.

The contract is checked twice: both real adapters keep every rule, and each broken adapter below, a mistake an
adapter could make, is reported under the rules written beside it.
"""

import anthropic
import pytest

from main import (
    MAX_TOKENS,
    RULES,
    SYSTEM,
    TEXT,
    AnthropicDesk,
    DeskError,
    Draft,
    OpenAIDesk,
    Triage,
    anthropic_scenario,
    contract_failures,
    openai_scenario,
    raises_kind,
    recorded_anthropic,
    recorded_openai,
)

# Mistakes an adapter could make, each on top of a real adapter.


class ReturnsTheMessage(AnthropicDesk):
    def triage(self, text):
        return self.client.messages.parse(
            model=self.model, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}], output_format=Triage
        )


class DraftOfBlocks(AnthropicDesk):
    def draft(self, text):
        message = self.client.messages.create(
            model=self.model, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}]
        )
        return Draft(message.content, self.provider, self.model)  # type: ignore[arg-type]


class StreamsEvents(OpenAIDesk):
    def stream(self, text):
        yield from self.client.responses.create(model=self.model, input=text, stream=True, store=False)


class UnmappedErrors(OpenAIDesk):
    def draft(self, text):
        response = self.client.responses.create(model=self.model, instructions=SYSTEM, input=text, store=False)
        return Draft(response.output_text, self.provider, self.model)


class EverythingRejected(AnthropicDesk):
    def draft(self, text):
        try:
            return super().draft(text)
        except DeskError as error:
            raise DeskError("rejected", self.provider, "everything") from error


class RefusalIsABadReply(OpenAIDesk):
    def draft(self, text):
        try:
            return super().draft(text)
        except DeskError as error:
            raise DeskError("bad_reply" if error.kind == "refused" else error.kind, self.provider, "") from error


class CutOffAccepted(AnthropicDesk):
    def draft(self, text):
        message = self.client.messages.create(
            model=self.model, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": text}]
        )
        if message.stop_reason == "refusal":
            raise DeskError("refused", self.provider, "refusal")
        return Draft("".join(b.text for b in message.content if b.type == "text"), self.provider, self.model)

    # The errors are left to the real draft's mapping, which this one skips: only the cut-off rule is the point.
    def triage(self, text):
        return super().triage(text)


class TriageUnchecked(OpenAIDesk):
    def triage(self, text):
        response = self.client.responses.create(model=self.model, input=text, store=False)
        return Triage.model_construct(**__import__("json").loads(response.output_text))


class StreamStopsQuietly(AnthropicDesk):
    def stream(self, text):
        try:
            yield from super().stream(text)
        except DeskError:
            return


class Explodes(AnthropicDesk):
    def triage(self, text):
        raise RuntimeError("broken")

    def draft(self, text):
        raise RuntimeError("broken")

    def stream(self, text):
        raise RuntimeError("broken")


def anthropic_as(cls):
    def make(name):
        desk = anthropic_scenario(name)
        return cls(desk.client, desk.model)

    return make


def openai_as(cls):
    def make(name):
        desk = openai_scenario(name)
        return cls(desk.client, desk.model)

    return make


# Both real adapters keep the whole contract.


@pytest.mark.parametrize("make", [anthropic_scenario, openai_scenario], ids=["anthropic", "openai"])
def test_every_real_adapter_keeps_every_rule(make):
    assert contract_failures(make) == []


# Each mistake is caught: the rules it is about are among those the contract reports.


@pytest.mark.parametrize(
    ("make", "broken"),
    [
        (anthropic_as(ReturnsTheMessage), ["triage returns a Triage"]),
        (anthropic_as(DraftOfBlocks), ["draft returns a Draft of plain text"]),
        (openai_as(StreamsEvents), ["stream yields plain text"]),
        (openai_as(UnmappedErrors), ["a busy service is unavailable", "a wrong key is rejected"]),
        (
            anthropic_as(EverythingRejected),
            ["a busy service is unavailable", "a refusal is refused", "a cut-off reply is a bad reply"],
        ),
        (openai_as(RefusalIsABadReply), ["a refusal is refused"]),
        (
            anthropic_as(CutOffAccepted),
            ["a busy service is unavailable", "a wrong key is rejected", "a cut-off reply is a bad reply"],
        ),
        (openai_as(TriageUnchecked), ["a reply that is not a triage is a bad reply"]),
        (anthropic_as(StreamStopsQuietly), ["a stream that fails raises our error"]),
    ],
    ids=lambda value: value[0] if isinstance(value, list) else "",
)
def test_each_mistake_is_caught_by_the_rules_it_breaks(make, broken):
    assert set(broken) <= set(contract_failures(make))


def test_a_desk_that_raises_anything_else_breaks_every_rule_and_the_check_does_not_crash():
    try:
        failures = contract_failures(anthropic_as(Explodes))
    except RuntimeError:
        pytest.fail("the contract stopped on the desk's exception instead of reporting it")
    assert failures == list(RULES)


# raises_kind on its own.


def test_raises_kind_wants_our_error_of_that_kind_and_nothing_else():
    def raising(error):
        def call():
            raise error

        return call

    assert raises_kind(raising(DeskError("refused", "x", "")), "refused")
    assert not raises_kind(raising(DeskError("refused", "x", "")), "bad_reply")
    assert raises_kind(raising(DeskError("bad_reply", "x", "")), None)
    assert not raises_kind(raising(ValueError("no")), None)
    assert not raises_kind(lambda: "an answer", "refused")


def test_a_provider_error_never_counts_as_ours():
    client, _ = recorded_anthropic("overloaded")
    assert not raises_kind(
        lambda: client.messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": TEXT}]), None
    )
    assert issubclass(anthropic.OverloadedError, Exception) and not issubclass(anthropic.OverloadedError, DeskError)


def test_the_contract_plays_each_rule_on_a_fresh_desk():
    played: list[str] = []

    def make(name):
        played.append(name)
        return anthropic_scenario(name)

    contract_failures(make)
    assert sorted(played) == sorted(RULES.values())
    client, _ = recorded_openai("openai_drafted")
    assert OpenAIDesk(client, "gpt-6.2-sol").draft(TEXT).provider == "openai"


class DraftOfAKind(Draft):
    pass


class DraftSubclass(AnthropicDesk):
    def draft(self, text):
        draft = super().draft(text)
        return DraftOfAKind(draft.text, draft.provider, draft.model)


class WrongProvider(OpenAIDesk):
    def draft(self, text):
        draft = super().draft(text)
        return Draft(draft.text, "someone-else", draft.model)


class WrongModel(AnthropicDesk):
    def draft(self, text):
        draft = super().draft(text)
        return Draft(draft.text, draft.provider, "another-model")


class StreamsNothing(OpenAIDesk):
    def stream(self, text):
        return iter([])


@pytest.mark.parametrize(
    ("make", "rule"),
    [
        (anthropic_as(DraftSubclass), "draft returns a Draft of plain text"),
        (openai_as(WrongProvider), "draft returns a Draft of plain text"),
        (anthropic_as(WrongModel), "draft returns a Draft of plain text"),
        (openai_as(StreamsNothing), "stream yields plain text"),
    ],
)
def test_a_draft_of_another_type_or_author_or_an_empty_stream_is_reported(make, rule):
    assert rule in contract_failures(make)


def test_a_factory_that_fails_to_build_the_desk_breaks_every_rule_and_the_check_does_not_crash():
    def make(name):
        raise RuntimeError("no such adapter")

    try:
        failures = contract_failures(make)
    except RuntimeError:
        pytest.fail("the contract stopped when the desk could not be built")
    assert failures == list(RULES)


class EmptyDraftAccepted(OpenAIDesk):
    def draft(self, text):
        response = self.client.responses.create(model=self.model, input=text, store=False)
        return Draft(response.output_text or "(nothing)", self.provider, self.model)


def test_a_desk_that_passes_an_empty_reply_off_as_a_draft_is_reported():
    assert "an empty reply is a bad reply" in contract_failures(openai_as(EmptyDraftAccepted))


class TriageOfAKind(Triage):
    pass


class TriageSubclass(OpenAIDesk):
    def triage(self, text):
        return TriageOfAKind(**super().triage(text).model_dump())


def test_a_subclass_of_triage_with_the_right_fields_is_reported():
    # A subclass can add behaviour the front desk never asked for, so the rule wants Triage itself.
    assert "triage returns a Triage" in contract_failures(openai_as(TriageSubclass))
