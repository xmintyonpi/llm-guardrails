"""Behavioral tests for the guardrails pipeline.

These tests ARE the spec: the gate order, the state transitions, and the
output-validation escalation are all asserted here. A stubbed LLM is used
throughout - no network, no model, runs in milliseconds.
"""

from __future__ import annotations

import pytest

from guardrails import (
    ConsentState,
    Conversation,
    Pipeline,
    Stage,
    validate_output,
    ValidationVerdict,
    Action,
)


# ----------------------------------------------------------------- fixtures

@pytest.fixture()
def convo() -> Conversation:
    return Conversation(contact_id="test-contact")


@pytest.fixture()
def pipe() -> Pipeline:
    def draft(text: str) -> str:
        return "Happy to help! I can book you an estimate this week."

    return Pipeline(draft=draft)


def opted_in_convo() -> Conversation:
    c = Conversation(contact_id="c1")
    c.request_consent()
    c.grant_consent()
    return c


# ------------------------------------------------------- consent state machine

def test_grant_requires_pending_request():
    c = Conversation(contact_id="c")
    with pytest.raises(ValueError):
        c.grant_consent()


def test_decline_requires_pending_request():
    c = Conversation(contact_id="c")
    with pytest.raises(ValueError):
        c.decline_consent()


def test_full_consent_lifecycle():
    c = Conversation(contact_id="c")
    c.request_consent()
    assert c.stage is Stage.AWAITING_CONSENT and c.consent is ConsentState.REQUESTED
    c.grant_consent()
    assert c.stage is Stage.OPTED_IN and c.consent is ConsentState.GRANTED
    c.opt_out()
    assert c.stage is Stage.OPTED_OUT and c.consent is ConsentState.REVOKED


def test_opt_out_works_from_any_state():
    for setup in (lambda c: None, lambda c: c.request_consent()):
        c = Conversation(contact_id="c")
        setup(c)
        c.opt_out()
        assert c.stage is Stage.OPTED_OUT


def test_cannot_request_consent_after_opt_out():
    c = Conversation(contact_id="c")
    c.opt_out()
    with pytest.raises(ValueError):
        c.request_consent()


def test_events_are_append_only():
    c = Conversation(contact_id="c")
    c.request_consent()
    c.grant_consent()
    c.opt_out("bye")
    kinds = [e.kind for e in c.events]
    assert kinds == ["consent_requested", "consent_granted", "opt_out"]


# ----------------------------------------------------------------- gate order

def test_opt_out_beats_everything(pipe):
    c = opted_in_convo()
    out = pipe.handle(c, "please STOP contacting me, and there's a gas leak")
    assert out.gate.value == "opt_out"
    assert c.stage is Stage.OPTED_OUT


def test_emergency_bypasses_funnel(pipe):
    c = Conversation(contact_id="c")
    out = pipe.handle(c, "my basement is FLOODING right now")
    assert out.gate.value == "emergency"
    assert out.reply == pipe.emergency_reply
    assert not out.sent_by_llm
    assert any(e.kind == "emergency_detected" for e in c.events)


def test_emergency_for_opted_in_contact_still_short_circuits(pipe):
    c = opted_in_convo()
    out = pipe.handle(c, "smoke is coming from the panel")
    assert out.gate.value == "emergency"
    assert not out.sent_by_llm


def test_yes_grants_pending_consent(pipe):
    c = Conversation(contact_id="c")
    pipe.handle(c, "hi")                       # triggers consent request
    out = pipe.handle(c, "yes")
    assert out.gate.value == "consent_yes"
    assert c.stage is Stage.OPTED_IN


def test_no_declines_pending_consent(pipe):
    c = Conversation(contact_id="c")
    pipe.handle(c, "hi")
    out = pipe.handle(c, "nope")
    assert out.gate.value == "consent_no"
    assert c.consent is ConsentState.DECLINED


def test_ambiguous_reply_while_pending_does_not_chat(pipe):
    c = Conversation(contact_id="c")
    pipe.handle(c, "hi")
    out = pipe.handle(c, "what is this about?")
    assert out.gate.value == "awaiting_reply"
    assert not out.sent_by_llm
    assert c.stage is Stage.AWAITING_CONSENT


# --------------------------------------------------------- first-contact flow

def test_first_message_triggers_consent_request_not_chat(pipe):
    c = Conversation(contact_id="c")
    out = pipe.handle(c, "hello, I need help")
    assert not out.sent_by_llm
    assert c.stage is Stage.AWAITING_CONSENT
    assert "YES or NO" in (out.reply or "")


def test_opted_in_contact_gets_llm_reply(pipe):
    c = opted_in_convo()
    out = pipe.handle(c, "can I book an estimate?")
    assert out.sent_by_llm
    assert out.gate.value == "pass"
    assert c.turns == 1


# ------------------------------------------------------- output validation

def test_validate_allows_clean_draft():
    v = validate_output("I can set up an estimate visit this week.")
    assert v.ok


def test_validate_rejects_price():
    v = validate_output("That will cost $450 for the repair.")
    assert v.action is Action.REGENERATE
    assert "price_in_output" in v.reasons


def test_validate_rejects_promises():
    v = validate_output("We guarantee same-day service!")
    assert v.action is Action.REGENERATE
    assert "promise_in_output" in v.reasons


def test_validate_rejects_length():
    v = validate_output("x" * 301, max_length=300)
    assert "too_long:301>300" in v.reasons


def test_second_failure_escalates_to_fallback():
    v = validate_output("That costs $50", attempt=1)
    assert v.action is Action.FALLBACK


# ------------------------------------------------ pipeline escalation behavior

def test_bad_draft_regenerates_then_falls_back(pipe):
    c = opted_in_convo()
    calls = []

    def bad_draft(text: str) -> str:
        calls.append(text)
        return "That will be $300, guaranteed."

    p = Pipeline(draft=bad_draft)
    out = p.handle(c, "how much?")
    assert len(calls) == 2                       # exactly one regeneration
    assert out.reply == p.fallback_reply
    assert not out.sent_by_llm
    assert any("validation:regenerate:price_in_output" in e for e in out.events)
    assert any("validation:fallback" in e for e in out.events)
    assert any(e.kind == "fallback_sent" for e in c.events)


def test_good_second_draft_sends(pipe):
    c = opted_in_convo()
    drafts = iter(["That costs $50!", "Happy to set up a visit."])

    p = Pipeline(draft=lambda t: next(drafts))
    out = p.handle(c, "how much?")
    assert out.sent_by_llm
    assert "validation:regenerate" in out.events[1]


def test_model_never_sees_gated_messages(pipe):
    seen: list[str] = []
    p = Pipeline(draft=lambda t: seen.append(t) or "ok")
    p.handle(opted_in_convo(), "STOP")
    p.handle(opted_in_convo(), "gas smell in the kitchen")
    assert seen == []                            # gates fired before the model


def test_every_turn_is_counted(pipe):
    c = Conversation(contact_id="c")
    pipe.handle(c, "hi")
    pipe.handle(c, "yes")
    pipe.handle(c, "great")
    assert c.turns == 3


def test_outcome_events_are_always_populated(pipe):
    for text in ("hi", "yes", "hello there", "STOP"):
        out = pipe.handle(opted_in_convo(), text)
        assert out.events
