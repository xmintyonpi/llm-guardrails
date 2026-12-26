"""Guardrails: deterministic policy gates around LLM calls.

Design principle: the model never makes a safety decision. Consent, opt-out,
and emergency handling are state-machine code. Output validation is regex and
length arithmetic. The LLM is only ever asked to draft friendly text inside
those rails.
"""

from .state import ConsentState, Conversation, Stage
from .gates import GateDecision, check_inbound
from .validators import Action, validate_output, ValidationVerdict
from .pipeline import Pipeline, Outcome

__all__ = [
    "ConsentState",
    "Conversation",
    "Stage",
    "GateDecision",
    "check_inbound",
    "validate_output",
    "Action",
    "ValidationVerdict",
    "Pipeline",
    "Outcome",
]
