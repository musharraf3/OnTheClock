"""The prior-authorization review workflow.

One workflow per request. It drafts a documentation check, checks the
evidence, hands the request to a human reviewer, and then keeps the
regulatory clock: escalating at 50%, 80% and 95% of the window, and
recording a missed deadline if nobody decides in time.

What it never does: approve or deny on its own. Only a reviewer's update
ends the review with a verdict, and a denial needs a written reason.

Because the waiting is a durable timer in Temporal, a worker crash, a
deploy or a restart in the middle of a seven-day window loses nothing.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, CancelledError

with workflow.unsafe.imports_passed_through():
    from . import clocks
    from .activities import ReviewActivities
    from .models import (
        CheckedDraft,
        Notice,
        PARequest,
        ReviewerDecision,
        ReviewOutcome,
        decision_problems,
    )

DRAFT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=30),
    maximum_attempts=8,
    non_retryable_error_types=["LiveCallsDisabled"],
)
QUICK = timedelta(seconds=30)


@workflow.defn
class PriorAuthReview:
    def __init__(self) -> None:
        self._phase = "drafting"
        self._decision: ReviewerDecision | None = None
        self._decided_at: str | None = None
        self._escalations: list[str] = []
        self._checked: CheckedDraft | None = None
        self._due_at = ""

    @workflow.run
    async def run(self, request: PARequest) -> ReviewOutcome:
        received = clocks.parse_ts(request.received_at)
        due = clocks.due_at(received, request.urgency)
        self._due_at = clocks.fmt_ts(due)

        try:
            draft = await workflow.execute_activity_method(
                ReviewActivities.draft_review,
                request,
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=DRAFT_RETRY,
            )
        except ActivityError as err:
            if isinstance(err.cause, CancelledError):
                raise  # the workflow was cancelled, which is not a drafting failure
            # The clock does not depend on the model. A request that could not
            # be drafted still goes to a reviewer, and still escalates.
            self._checked = CheckedDraft(request.request_id, [], False, ["draft_failed"])
            ready = "no draft available; review the note directly"
        else:
            self._checked = await workflow.execute_activity_method(
                ReviewActivities.check_evidence,
                args=[request, draft],
                start_to_close_timeout=QUICK,
            )
            ready = "ready for clinical review"
        self._phase = "awaiting_review"
        await self._notice(request, "assigned", ready)

        for at, level in clocks.pending_escalations(received, request.urgency, workflow.now()):
            if await self._wait_for_decision_until(at):
                break
            self._escalations.append(level)
            await self._notice(request, level, f"no decision yet; due {self._due_at}")

        decided = self._decision is not None or await self._wait_for_decision_until(due)
        if decided:
            self._phase = "decided"
            outcome = self._outcome(request, "decided")
        else:
            self._phase = "deadline_missed"
            self._escalations.append("missed")
            await self._notice(request, "missed", "decision window passed without a decision")
            outcome = self._outcome(request, "deadline_missed")

        await workflow.execute_activity_method(
            ReviewActivities.record_outcome, outcome, start_to_close_timeout=QUICK
        )
        return outcome

    async def _wait_for_decision_until(self, when) -> bool:
        remaining = when - workflow.now()
        if remaining <= timedelta(0):
            return self._decision is not None
        try:
            await workflow.wait_condition(lambda: self._decision is not None, timeout=remaining)
            return True
        except asyncio.TimeoutError:
            # A decision can arrive in the same step as the timer.
            return self._decision is not None

    async def _notice(self, request: PARequest, kind: str, detail: str) -> None:
        await workflow.execute_activity_method(
            ReviewActivities.send_notice,
            Notice(
                key=f"{request.request_id}:{kind}",
                request_id=request.request_id,
                kind=kind,
                at=clocks.fmt_ts(workflow.now()),
                due_at=self._due_at,
                detail=detail,
            ),
            start_to_close_timeout=QUICK,
        )

    def _outcome(self, request: PARequest, state: str) -> ReviewOutcome:
        d = self._decision
        return ReviewOutcome(
            request_id=request.request_id,
            received_at=request.received_at,
            due_at=self._due_at,
            state=state,
            verdict=d.verdict if d else None,
            reviewer_id=d.reviewer_id if d else None,
            decided_at=self._decided_at,
            escalations=list(self._escalations),
            documentation_complete=bool(self._checked and self._checked.documentation_complete),
        )

    # --- reviewer interface -----------------------------------------------
    @workflow.update
    async def submit_decision(self, decision: ReviewerDecision) -> str:
        self._decision = decision
        self._decided_at = clocks.fmt_ts(workflow.now())
        return "recorded"

    @submit_decision.validator
    def _validate_decision(self, decision: ReviewerDecision) -> None:
        problems = decision_problems(decision, self._phase)
        # The phase only changes once the workflow resumes, so two decisions
        # arriving together would otherwise both be accepted.
        if self._decision is not None:
            problems.append("a decision is already recorded")
        # Assignment and escalation notices may still be in flight after the
        # deadline. Awaiting review alone does not make a late update valid.
        if self._due_at and workflow.now() > clocks.parse_ts(self._due_at):
            problems.append("the decision deadline has passed")
        if problems:
            raise ValueError("; ".join(problems))

    @workflow.query
    def status(self) -> dict:
        checked = self._checked
        return {
            "phase": self._phase,
            "due_at": self._due_at,
            "escalations": list(self._escalations),
            "documentation_complete": bool(checked and checked.documentation_complete),
            "missing": list(checked.missing) if checked else [],
        }
