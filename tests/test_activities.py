"""Retry safety of the activities, checked without a Temporal server.

The workflow tests show the timers and escalations on Temporal's test
server. These tests pin the two promises the activities make on their own,
so they run everywhere, including where that server can't be downloaded:

* a draft that finished is never paid for again, even by a new worker
  process reading the same ledger;
* a notice is sent once per request and kind, however often it is retried.
"""

from __future__ import annotations

from dataclasses import asdict

import pytest

from ontheclock.activities import ReviewActivities
from ontheclock.adversaries import Tamperer
from ontheclock.evaluation import load_cases, request_from_case
from ontheclock.ledger import Ledger
from ontheclock.models import Notice, ReviewOutcome
from ontheclock.simllm import RateLimited, SimConfig, SimulatedModel

FAST = SimConfig(latency_s=0.0, jitter_s=0.0, rate_limit_p=0.0)


class WorkerDied(Exception):
    """Stands in for the worker process dying while a call is in flight."""


class CrashAfterBilling(SimulatedModel):
    """Bills the call, then dies before the answer comes back, ``crashes`` times."""

    def __init__(self, crashes: int):
        super().__init__(FAST)
        self.crashes = crashes
        self.calls = 0

    async def draft(self, request, criteria, on_billed=None):
        self.calls += 1
        if self.calls <= self.crashes:
            if on_billed is not None:
                on_billed(self.cost_of(request, criteria))
            raise WorkerDied("killed mid-call")
        return await super().draft(request, criteria, on_billed=on_billed)


class AlwaysRateLimited(SimulatedModel):
    def __init__(self):
        super().__init__(SimConfig(latency_s=0.0, jitter_s=0.0, rate_limit_p=1.0))


def case_request(case_id: str = "L1"):
    case = next(c for c in load_cases() if c["case_id"] == case_id)
    return request_from_case(case)


async def test_finished_draft_is_reused_not_rebought(tmp_path):
    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    req = case_request()
    first = await acts.draft_review(req)
    again = await acts.draft_review(req)
    assert asdict(again) == asdict(first)
    t = acts.ledger.totals()
    assert t["drafting_calls"] == 1
    assert t["extra_calls"] == 0


async def test_new_worker_reads_the_draft_the_old_one_paid_for(tmp_path):
    path = tmp_path / "l.db"
    req = case_request()
    await ReviewActivities(SimulatedModel(FAST), Ledger(path)).draft_review(req)

    # A fresh process: new model, new ledger object, same database file.
    fresh = CrashAfterBilling(crashes=99)
    acts = ReviewActivities(fresh, Ledger(path))
    await acts.draft_review(req)
    assert fresh.calls == 0
    assert acts.ledger.totals()["drafting_calls"] == 1


async def test_call_lost_mid_flight_is_counted_and_paid_once_more(tmp_path):
    model = CrashAfterBilling(crashes=1)
    acts = ReviewActivities(model, Ledger(tmp_path / "l.db"))
    req = case_request()
    with pytest.raises(WorkerDied):
        await acts.draft_review(req)
    await acts.draft_review(req)  # Temporal's retry
    await acts.draft_review(req)  # a later replay of the same activity
    t = acts.ledger.totals()
    assert model.calls == 2
    assert t["drafting_calls"] == 2
    assert t["calls_lost_mid_flight"] == 1
    assert t["extra_calls"] == 1
    assert acts.ledger.requests_with_finished_draft() == 1


async def test_rate_limited_call_is_not_billed(tmp_path):
    acts = ReviewActivities(AlwaysRateLimited(), Ledger(tmp_path / "l.db"))
    with pytest.raises(RateLimited):
        await acts.draft_review(case_request())
    assert acts.ledger.totals()["drafting_calls"] == 0
    assert acts.ledger.cached(f"{case_request().request_id}:draft") is None


def notice(kind: str = "assigned") -> Notice:
    return Notice(
        key=f"L1:{kind}",
        request_id="L1",
        kind=kind,
        at="2026-12-01T15:00:00Z",
        due_at="2026-12-08T15:00:00Z",
        detail="ready for clinical review",
    )


async def test_retried_notice_pages_the_reviewer_once(tmp_path):
    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    sent = [await acts.send_notice(notice()) for _ in range(4)]
    assert sent == [True, False, False, False]
    assert await acts.send_notice(notice("halfway")) is True
    t = acts.ledger.totals()
    assert t["notifications"] == 2
    assert t["notification_attempts"] == 5
    kinds = sorted(row["kind"] for row in acts.ledger.outbox())
    assert kinds == ["assigned", "halfway"]


async def test_outcome_is_recorded_once(tmp_path):
    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    outcome = ReviewOutcome(
        request_id="L1",
        received_at="2026-12-01T15:00:00Z",
        due_at="2026-12-08T15:00:00Z",
        state="deadline_missed",
        verdict=None,
        reviewer_id=None,
        decided_at=None,
        escalations=["halfway", "at_risk", "final_warning", "missed"],
        documentation_complete=True,
    )
    assert await acts.record_outcome(outcome) is True
    assert await acts.record_outcome(outcome) is False
    rows = [r for r in acts.ledger.outbox() if r["kind"] == "outcome"]
    assert len(rows) == 1 and rows[0]["payload"]["verdict"] is None


async def test_check_evidence_routes_tampered_findings_away_from_evidence(tmp_path):
    from ontheclock import criteria as criteria_mod

    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    req = case_request("L3")  # planned therapy, no imaging
    tampered = Tamperer(load_cases()).draft(req, criteria_mod.load(req.service))
    assert all(f.status == "met" for f in tampered.findings)
    checked = await acts.check_evidence(req, tampered)
    assert not checked.documentation_complete
    assert set(checked.missing) >= {"conservative_care", "radiographs"}
