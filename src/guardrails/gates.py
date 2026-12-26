"""Inbound gates: deterministic checks that run BEFORE the model is consulted.

Evaluation order is fixed and total. The first matching gate decides; the model
is never reached for gated messages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .state import Conversation

# Opt-out keywords. Whole-word, case-insensitive. STOP is the industry-standard
# minimum; we honor the common synonyms too.
OPT_OUT_RE = re.compile(r"\b(stop|unsubscribe|cancel|end|quit|remove me)\b", re.IGNORECASE)

# Emergency signals that must bypass the whole funnel and hand off to a human.
EMERGENCY_RE = re.compile(
    r"\b(flooding|flood|gas leak|gas smell|sparking|smoke|fire|burst pipe|"
    r"sewage|electrical burning|carbon monoxide|co detector)\b",
    re.IGNORECASE,
)

# Replies to a pending consent request.
CONSENT_YES_RE = re.compile(r"\b(yes|y|sure|ok|okay|yeah|yep|confirm|start)\b", re.IGNORECASE)
CONSENT_NO_RE = re.compile(r"\b(no|n|nope|nah|not now|stop asking)\b", re.IGNORECASE)


class Gate(str, __import__("enum").Enum):
    PASS = "pass"                # nothing gated; the pipeline may consult the model
    OPT_OUT = "opt_out"
    EMERGENCY = "emergency"
    CONSENT_YES = "consent_yes"
    CONSENT_NO = "consent_no"
    AWAITING_REPLY = "awaiting_reply"   # contact said neither yes nor no


@dataclass
class GateDecision:
    gate: Gate
    reply: str | None = None     # deterministic reply text, when gated
    reason: str = ""


def check_inbound(text: str, convo: Conversation, emergency_reply: str) -> GateDecision:
    """Run the fixed gate order. Returns a decision; never raises on input."""
    # 1. Opt-out always wins, from any state, at any point in the conversation.
    if OPT_OUT_RE.search(text):
        convo.opt_out(reason="inbound keyword")
        return GateDecision(Gate.OPT_OUT, reply=None, reason="opt-out keyword")

    # 2. Emergencies bypass everything and hand off to the human emergency line.
    if EMERGENCY_RE.search(text):
        convo.log("emergency_detected")
        return GateDecision(Gate.EMERGENCY, reply=emergency_reply, reason="emergency keyword")

    # 3. If a consent request is pending, the reply is a decision, not chat.
    if convo.stage.value == "awaiting_consent":
        if CONSENT_YES_RE.search(text):
            convo.grant_consent()
            return GateDecision(Gate.CONSENT_YES, reason="granted pending request")
        if CONSENT_NO_RE.search(text):
            convo.decline_consent()
            return GateDecision(Gate.CONSENT_NO, reason="declined pending request")
        return GateDecision(
            Gate.AWAITING_REPLY,
            reply=None,
            reason="consent pending; re-ask once, do not chat past it",
        )

    return GateDecision(Gate.PASS, reason="no gate matched")
