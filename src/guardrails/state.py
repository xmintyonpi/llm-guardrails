"""Conversation and consent state machines."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime, timezone


class Stage(str, enum.Enum):
    NEW = "new"
    AWAITING_CONSENT = "awaiting_consent"
    OPTED_IN = "opted_in"
    OPTED_OUT = "opted_out"


class ConsentState(str, enum.Enum):
    NONE = "none"
    REQUESTED = "requested"
    GRANTED = "granted"
    DECLINED = "declined"
    REVOKED = "revoked"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Event:
    """One append-only record of something the guardrails did or observed."""

    kind: str
    detail: str = ""
    at: datetime = field(default_factory=utcnow)

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return f"Event({self.kind!r}, {self.detail!r})"


@dataclass
class Conversation:
    """Per-contact state. Events are append-only; nothing is ever deleted."""

    contact_id: str
    stage: Stage = Stage.NEW
    consent: ConsentState = ConsentState.NONE
    turns: int = 0
    opted_out_at: datetime | None = None
    events: list[Event] = field(default_factory=list)

    def log(self, kind: str, detail: str = "") -> Event:
        event = Event(kind=kind, detail=detail)
        self.events.append(event)
        return event

    # ---- consent transitions (explicit, total, testable) -------------------

    def request_consent(self) -> None:
        if self.stage is Stage.OPTED_OUT:
            raise ValueError("cannot request consent from an opted-out contact")
        self.consent = ConsentState.REQUESTED
        self.stage = Stage.AWAITING_CONSENT
        self.log("consent_requested")

    def grant_consent(self) -> None:
        if self.consent is not ConsentState.REQUESTED:
            raise ValueError(f"cannot grant from state {self.consent.value!r}")
        self.consent = ConsentState.GRANTED
        self.stage = Stage.OPTED_IN
        self.log("consent_granted")

    def decline_consent(self) -> None:
        if self.consent is not ConsentState.REQUESTED:
            raise ValueError(f"cannot decline from state {self.consent.value!r}")
        self.consent = ConsentState.DECLINED
        self.stage = Stage.NEW
        self.log("consent_declined")

    def opt_out(self, reason: str = "") -> None:
        """Revocable at any time, from any state. The contact always wins."""
        self.consent = ConsentState.REVOKED if self.consent is ConsentState.GRANTED else ConsentState.DECLINED
        self.stage = Stage.OPTED_OUT
        self.opted_out_at = utcnow()
        self.log("opt_out", reason)
