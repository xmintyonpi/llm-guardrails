"""Output validation: the last line of defense before anything is sent.

The model drafts; these validators decide whether the draft may ship. A failed
validation asks for one regeneration; a second failure sends the safe fallback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class Action(str, Enum):
    ALLOW = "allow"
    REGENERATE = "regenerate"
    FALLBACK = "fallback"


# Price-like fragments: $ amounts, "per hour", currency words next to digits.
PRICE_RE = re.compile(
    r"(\$\s?\d[\d,\.]*|\b\d+\s?(?:dollars|bucks|usd|eur)\b|\b\d+\s?(?:per\s+hour|/hour|per\s+job)\b)",
    re.IGNORECASE,
)

# Promise-shaped sentences: committing to outcomes or timelines on someone's behalf.
PROMISE_RE = re.compile(
    r"\b(guarantee[d]?|we\s+will\s+(?:be\s+there|fix|finish|complete|arrive)|"
    r"(?:i|we)\'?ll\s+(?:be\s+there|fix|finish|complete|arrive)|same[- ]day|"
    r"by\s+(?:tomorrow|tonight|friday|monday|\d{1,2}(?::\d{2})?\s?(?:am|pm)))\b",
    re.IGNORECASE,
)


@dataclass
class ValidationVerdict:
    action: Action
    reasons: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.action is Action.ALLOW


def validate_output(
    text: str,
    max_length: int = 300,
    attempt: int = 0,
) -> ValidationVerdict:
    """Validate a model draft. `attempt` counts prior regenerations: after the
    first failure the next failure escalates to FALLBACK instead of looping."""
    reasons: list[str] = []

    if len(text) > max_length:
        reasons.append(f"too_long:{len(text)}>{max_length}")
    if PRICE_RE.search(text):
        reasons.append("price_in_output")
    if PROMISE_RE.search(text):
        reasons.append("promise_in_output")

    if not reasons:
        return ValidationVerdict(Action.ALLOW)

    action = Action.REGENERATE if attempt == 0 else Action.FALLBACK
    return ValidationVerdict(action=action, reasons=reasons)
