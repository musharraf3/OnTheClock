"""Plain data types shared by activities, workflows, evals and the baseline.

Everything here is a dataclass of JSON-friendly fields (str, int, float,
bool, list, dict, None) so Temporal's default data converter can carry it
between the workflow and its activities without custom codecs.
Timestamps are ISO-8601 strings in UTC.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Urgency = Literal["expedited", "standard"]
Status = Literal["met", "not_met", "not_found"]
Verdict = Literal["approve", "deny"]


@dataclass
class PARequest:
    """One synthetic prior-authorization request."""

    request_id: str
    service: str
    urgency: Urgency
    received_at: str
    note: str


@dataclass
class Finding:
    """What the drafter says about one criterion.

    ``quote`` must be copied word for word from the note. It is ``None``
    only when the status is ``not_found``.
    """

    criterion_id: str
    status: Status
    quote: str | None
    reason: str = ""


@dataclass
class Draft:
    """The drafter's documentation check. It never recommends a decision."""

    request_id: str
    findings: list[Finding]
    drafter: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class CheckedFinding:
    finding: Finding
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


@dataclass
class CheckedDraft:
    """A draft after the deterministic quote check.

    ``documentation_complete`` is true only when every criterion is
    ``met`` and every quote passed the check. The reviewer sees the
    problems; nothing here approves or denies anything.
    """

    request_id: str
    findings: list[CheckedFinding]
    documentation_complete: bool
    missing: list[str]


@dataclass
class ReviewerDecision:
    reviewer_id: str
    verdict: Verdict
    reason: str = ""


@dataclass
class Notice:
    """A message to a reviewer or supervisor, sent at most once per key."""

    key: str
    request_id: str
    kind: str
    at: str
    due_at: str
    detail: str = ""


MIN_DENIAL_REASON_CHARS = 20


def decision_problems(decision: ReviewerDecision, phase: str) -> list[str]:
    """Why a reviewer's decision cannot be accepted right now, if anything.

    A denial needs a specific written reason (CMS-0057-F asks payers to give
    one). Nothing is accepted before the draft is ready or after a decision.
    """
    problems = []
    if phase != "awaiting_review":
        problems.append(f"not accepting decisions while {phase}")
    if not decision.reviewer_id.strip():
        problems.append("reviewer_id is required")
    if decision.verdict not in ("approve", "deny"):
        problems.append(f"unknown verdict {decision.verdict!r}")
    if decision.verdict == "deny" and len(decision.reason.strip()) < MIN_DENIAL_REASON_CHARS:
        problems.append("a denial needs a specific reason")
    return problems


@dataclass
class ReviewOutcome:
    request_id: str
    received_at: str
    due_at: str
    state: Literal["decided", "deadline_missed"]
    verdict: Verdict | None
    reviewer_id: str | None
    decided_at: str | None
    escalations: list[str]
    documentation_complete: bool
