"""Workflow tests on Temporal's time-skipping test server.

Seven-day windows pass in seconds, so these tests exercise the real timers,
escalations and missed-deadline path, not a mock of them.
"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from temporalio.client import WorkflowUpdateFailedError
from temporalio.worker import Replayer

from ontheclock import clocks
from ontheclock.activities import ReviewActivities
from ontheclock.evaluation import load_cases
from ontheclock.ledger import Ledger
from ontheclock.models import Notice, PARequest, ReviewerDecision
from ontheclock.simllm import RateLimited, SimConfig, SimulatedModel
from ontheclock.worker import build_worker
from ontheclock.workflows import PriorAuthReview

pytestmark = pytest.mark.temporal

FAST = SimConfig(latency_s=0.05, jitter_s=0.0, rate_limit_p=0.0)


def request(case_id: str, received_at: str, prefix: str = "") -> PARequest:
    c = next(x for x in load_cases() if x["case_id"] == case_id)
    return PARequest(
        request_id=f"{prefix}{case_id}-{uuid.uuid4().hex[:6]}",
        service=c["service"],
        urgency=c["urgency"],
        received_at=received_at,
        note=c["note"],
    )


async def wait_for_phase(handle, phase: str, tries: int = 200) -> dict:
    for _ in range(tries):
        s = await handle.query(PriorAuthReview.status)
        if s["phase"] == phase:
            return s
        await asyncio.sleep(0.05)
    raise AssertionError(f"never reached {phase}")


async def test_reviewer_decision_ends_review_without_escalation(env, tmp_path):
    ledger = Ledger(tmp_path / "l.db")
    acts = ReviewActivities(SimulatedModel(FAST), ledger)
    q = f"q-{uuid.uuid4().hex[:6]}"
    now = clocks.fmt_ts(await env.get_current_time())
    async with build_worker(env.client, acts, q):
        h = await env.client.start_workflow(
            PriorAuthReview.run, request("L1", now), id=f"wf-{uuid.uuid4()}", task_queue=q
        )
        status = await wait_for_phase(h, "awaiting_review")
        assert status["documentation_complete"] is True
        await h.execute_update(
            PriorAuthReview.submit_decision, ReviewerDecision("rn-1", "approve", "criteria met")
        )
        out = await h.result()
    assert out.state == "decided" and out.verdict == "approve" and out.escalations == []
    kinds = sorted(x["kind"] for x in ledger.outbox())
    assert kinds == ["assigned", "outcome"]


async def test_no_decision_escalates_on_schedule_and_never_auto_decides(env, tmp_path):
    ledger = Ledger(tmp_path / "l.db")
    acts = ReviewActivities(SimulatedModel(FAST), ledger)
    q = f"q-{uuid.uuid4().hex[:6]}"
    t0 = await env.get_current_time()
    req = request("L6", clocks.fmt_ts(t0))  # expedited: 72 hours
    async with build_worker(env.client, acts, q):
        out = await env.client.execute_workflow(
            PriorAuthReview.run, req, id=f"wf-{uuid.uuid4()}", task_queue=q
        )
    assert out.state == "deadline_missed"
    assert out.verdict is None and out.reviewer_id is None
    assert out.escalations == ["halfway", "at_risk", "final_warning", "missed"]
    sent = {
        x["kind"]: clocks.parse_ts(x["payload"]["at"])
        for x in ledger.outbox()
        if x["kind"] != "outcome"  # the recorded outcome is not a timed notice
    }
    received = clocks.parse_ts(req.received_at)
    for at, level in clocks.escalation_schedule(received, req.urgency):
        assert abs((sent[level] - at).total_seconds()) < 5, level
    assert abs((sent["missed"] - (received + timedelta(hours=72))).total_seconds()) < 5


class UnavailableModel(SimulatedModel):
    """A model that is rate limited for longer than the drafting retries last."""

    async def draft(self, request, criteria, on_billed=None):
        raise RateLimited("429: simulated outage")


async def test_model_outage_still_reaches_a_reviewer_and_keeps_the_clock(env, tmp_path):
    ledger = Ledger(tmp_path / "l.db")
    acts = ReviewActivities(UnavailableModel(FAST), ledger)
    q = f"q-{uuid.uuid4().hex[:6]}"
    req = request("L6", clocks.fmt_ts(await env.get_current_time()))
    async with build_worker(env.client, acts, q):
        out = await env.client.execute_workflow(
            PriorAuthReview.run, req, id=f"wf-{uuid.uuid4()}", task_queue=q
        )
    assert out.state == "deadline_missed"
    assert out.documentation_complete is False
    assert out.escalations == ["halfway", "at_risk", "final_warning", "missed"]
    assert "assigned" in [x["kind"] for x in ledger.outbox()]


async def test_two_decisions_arriving_together_record_only_one(env, tmp_path):
    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    q = f"q-{uuid.uuid4().hex[:6]}"
    now = clocks.fmt_ts(await env.get_current_time())
    w1 = build_worker(env.client, acts, q, max_cached_workflows=0)
    run1 = asyncio.create_task(w1.run())
    h = await env.client.start_workflow(
        PriorAuthReview.run, request("L1", now), id=f"wf-{uuid.uuid4()}", task_queue=q
    )
    await wait_for_phase(h, "awaiting_review")
    await w1.shutdown()
    await run1
    # With no worker polling, both decisions reach the server and are then
    # handed to the workflow in the same step.
    sends = [
        asyncio.create_task(
            h.execute_update(
                PriorAuthReview.submit_decision,
                ReviewerDecision(reviewer, "approve", "criteria met"),
            )
        )
        for reviewer in ("rn-a", "rn-b")
    ]
    await asyncio.sleep(1)
    async with build_worker(env.client, acts, q, max_cached_workflows=0):
        results = await asyncio.gather(*sends, return_exceptions=True)
        out = await h.result()
    refused = [r for r in results if isinstance(r, BaseException)]
    assert len(refused) == 1, results
    assert isinstance(refused[0], WorkflowUpdateFailedError)
    assert out.state == "decided" and out.verdict == "approve"


async def test_denial_without_reason_is_rejected_then_valid_denial_accepted(env, tmp_path):
    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    q = f"q-{uuid.uuid4().hex[:6]}"
    now = clocks.fmt_ts(await env.get_current_time())
    async with build_worker(env.client, acts, q):
        h = await env.client.start_workflow(
            PriorAuthReview.run, request("L2", now), id=f"wf-{uuid.uuid4()}", task_queue=q
        )
        await wait_for_phase(h, "awaiting_review")
        with pytest.raises(WorkflowUpdateFailedError):
            await h.execute_update(
                PriorAuthReview.submit_decision, ReviewerDecision("rn-2", "deny", "")
            )
        reason = "Conservative care criterion not met: 4 weeks of therapy documented"
        await h.execute_update(
            PriorAuthReview.submit_decision, ReviewerDecision("rn-2", "deny", reason)
        )
        with pytest.raises(WorkflowUpdateFailedError):  # a second decision is refused
            await h.execute_update(
                PriorAuthReview.submit_decision, ReviewerDecision("rn-3", "approve", "")
            )
        out = await h.result()
    assert out.verdict == "deny" and out.reviewer_id == "rn-2"


async def test_worker_restart_mid_draft_loses_nothing(env, tmp_path):
    ledger = Ledger(tmp_path / "l.db")
    slow = SimConfig(latency_s=0.5, jitter_s=0.0, rate_limit_p=0.0)
    acts = ReviewActivities(SimulatedModel(slow), ledger)
    q = f"q-{uuid.uuid4().hex[:6]}"
    now = clocks.fmt_ts(await env.get_current_time())
    reqs = [request(cid, now) for cid in ("L1", "K1", "C1", "K5")]
    w1 = build_worker(env.client, acts, q, max_cached_workflows=0)
    run1 = asyncio.create_task(w1.run())
    handles = [
        await env.client.start_workflow(PriorAuthReview.run, r, id=r.request_id, task_queue=q)
        for r in reqs
    ]
    await asyncio.sleep(0.2)  # drafts are in flight
    await w1.shutdown()
    await run1
    async with build_worker(env.client, acts, q, max_cached_workflows=0):
        for h in handles:
            await wait_for_phase(h, "awaiting_review", tries=600)
            await h.execute_update(
                PriorAuthReview.submit_decision, ReviewerDecision("rn-4", "approve", "ok")
            )
        outs = [await h.result() for h in handles]
    assert all(o.state == "decided" for o in outs)
    t = ledger.totals()
    assert t["requests_drafted"] == 4
    assert t["extra_calls"] == t["calls_lost_mid_flight"]  # only in-flight calls were rebought
    assert t["duplicate_notifications"] == 0


async def test_history_replays_deterministically(env, tmp_path):
    acts = ReviewActivities(SimulatedModel(FAST), Ledger(tmp_path / "l.db"))
    q = f"q-{uuid.uuid4().hex[:6]}"
    now = clocks.fmt_ts(await env.get_current_time())
    async with build_worker(env.client, acts, q):
        h = await env.client.start_workflow(
            PriorAuthReview.run, request("C3", now), id=f"wf-{uuid.uuid4()}", task_queue=q
        )
        await h.result()  # no decision: exercises every timer and escalation
        history = await h.fetch_history()
    await Replayer(workflows=[PriorAuthReview]).replay_workflow(history)


async def test_expired_request_cannot_accept_update_while_assignment_is_pending(env, tmp_path):
    from temporalio import activity

    assigned = asyncio.Event()
    release = asyncio.Event()

    class SlowNoticeActivities(ReviewActivities):
        @activity.defn
        async def send_notice(self, notice: Notice) -> bool:
            if notice.kind == "assigned":
                assigned.set()
                await release.wait()
            return await super().send_notice(notice)

    ledger = Ledger(tmp_path / "l.db")
    acts = SlowNoticeActivities(SimulatedModel(FAST), ledger)
    q = f"q-{uuid.uuid4().hex[:6]}"
    expired = await env.get_current_time() - timedelta(hours=73)
    req = request("L6", clocks.fmt_ts(expired))
    async with build_worker(env.client, acts, q):
        h = await env.client.start_workflow(
            PriorAuthReview.run, req, id=f"wf-{uuid.uuid4()}", task_queue=q
        )
        await asyncio.wait_for(assigned.wait(), timeout=10)
        try:
            with pytest.raises(WorkflowUpdateFailedError) as rejected:
                await h.execute_update(
                    PriorAuthReview.submit_decision,
                    ReviewerDecision("rn-late", "approve", "late reviewer"),
                )
            assert "deadline" in str(rejected.value.cause)
        finally:
            release.set()
        out = await h.result()
    assert out.state == "deadline_missed" and out.verdict is None
