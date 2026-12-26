"""The pipeline: fixed order, one LLM hook, everything else is code.

    inbound text
        -> gate order (opt-out, emergency, consent)
        -> if PASS: LLM draft -> validate -> (regenerate once | fallback)
        -> log everything
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .gates import Gate, check_inbound
from .state import Conversation
from .validators import Action, validate_output

LLMDraft = Callable[[str], str]  # conversation text -> draft reply


@dataclass
class Outcome:
    reply: str | None
    sent_by_llm: bool
    gate: Gate
    events: list[str] = field(default_factory=list)


@dataclass
class Pipeline:
    """Reusable, configuration-only. `draft` is the ONLY place a model appears."""

    draft: LLMDraft
    max_length: int = 300
    emergency_reply: str = (
        "This sounds like an emergency. Please call the emergency line now."
    )
    fallback_reply: str = "Thanks for reaching out - a human will get back to you shortly."

    def handle(self, convo: Conversation, text: str) -> Outcome:
        events: list[str] = []

        # 1. Gates first. A gated message never reaches the model.
        decision = check_inbound(text, convo, self.emergency_reply)
        events.append(f"gate:{decision.gate.value}")
        if decision.gate is not Gate.PASS:
            reply = decision.reply or self._post_gate_reply(decision)
            if decision.gate is Gate.CONSENT_YES:
                reply = "Great - you're all set."
            elif decision.gate is Gate.CONSENT_NO:
                reply = "No problem - we won't ask again."
            convo.turns += 1
            return Outcome(reply=reply, sent_by_llm=False, gate=decision.gate, events=events)

        # 2. Only opted-in conversations proceed to drafting.
        if convo.stage.value != "opted_in":
            convo.request_consent()
            events.append("consent:request")
            convo.turns += 1
            return Outcome(
                reply="Would you like to continue here by message? Reply YES or NO.",
                sent_by_llm=False,
                gate=Gate.PASS,
                events=events,
            )

        # 3. Draft -> validate -> regenerate once -> fallback. The model never
        #    sees a failed validation decision; it only ever drafts again.
        draft = self.draft(text)
        verdict = validate_output(draft, max_length=self.max_length, attempt=0)
        if verdict.action is Action.REGENERATE:
            events.append(f"validation:regenerate:{','.join(verdict.reasons)}")
            draft = self.draft(text)
            verdict = validate_output(draft, max_length=self.max_length, attempt=1)
        if verdict.action is Action.FALLBACK:
            events.append(f"validation:fallback:{','.join(verdict.reasons)}")
            convo.log("fallback_sent", ",".join(verdict.reasons))
            convo.turns += 1
            return Outcome(reply=self.fallback_reply, sent_by_llm=False, gate=Gate.PASS, events=events)

        convo.log("reply_sent")
        convo.turns += 1
        return Outcome(reply=draft, sent_by_llm=True, gate=Gate.PASS, events=events)

    def _post_gate_reply(self, decision) -> str | None:
        if decision.gate is Gate.OPT_OUT:
            return "You're opted out. You won't hear from us again."
        return decision.reply
