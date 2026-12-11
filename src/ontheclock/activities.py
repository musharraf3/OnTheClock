"""Temporal activities: the parts that touch the outside world.

Each one is safe to retry:

* ``draft_review`` checks the ledger's cache before paying for a call, so
  an answer that came back before a crash is not bought twice. A call that
  was still in flight when the worker died is paid for and lost; the
  ledger counts those so the chaos eval can report them honestly.
* ``send_notice`` writes to an outbox keyed by request and notice kind,
  so a retried activity cannot page a reviewer twice.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from temporalio import activity

from . import criteria as criteria_mod
from .ledger import Ledger
from .models import CheckedDraft, Draft, Finding, Notice, PARequest, ReviewOutcome
from .quotes import check_draft


def _draft_from_dict(d: dict[str, Any]) -> Draft:
    return Draft(
        request_id=d["request_id"],
        findings=[Finding(**f) for f in d["findings"]],
        drafter=d["drafter"],
        input_tokens=d["input_tokens"],
        output_tokens=d["output_tokens"],
        cost_usd=d["cost_usd"],
    )


class ReviewActivities:
    """Activities bound to a model and a ledger (dependency injection)."""

    def __init__(self, model: Any, ledger: Ledger):
        self.model = model
        self.ledger = ledger

    @activity.defn
    async def draft_review(self, request: PARequest) -> Draft:
        key = f"{request.request_id}:draft"
        hit = self.ledger.cached(key)
        if hit is not None:
            return _draft_from_dict(hit)
        crit = criteria_mod.load(request.service)
        call_ids: list[int] = []

        def billed(cost: float) -> None:
            call_ids.append(self.ledger.start_call(key, request.request_id, cost))

        draft = await self.model.draft(request, crit, on_billed=billed)
        self.ledger.store(key, asdict(draft))
        for call_id in call_ids:
            self.ledger.finish_call(call_id)
        return draft

    @activity.defn
    async def check_evidence(self, request: PARequest, draft: Draft) -> CheckedDraft:
        crit = criteria_mod.load(request.service)
        return check_draft(request.note, draft, list(crit.criteria))

    @activity.defn
    async def send_notice(self, notice: Notice) -> bool:
        return self.ledger.send_once(notice.key, notice.request_id, notice.kind, asdict(notice))

    @activity.defn
    async def record_outcome(self, outcome: ReviewOutcome) -> bool:
        return self.ledger.send_once(
            f"{outcome.request_id}:outcome", outcome.request_id, "outcome", asdict(outcome)
        )
