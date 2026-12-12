"""Chaos eval: kill the worker mid-run and check what survives.

    python evals/chaos_eval.py --requests 48 --crashes 3

Both arms process the same synthetic requests with the same simulated model
(latency, 15% rate limits, a bill for every admitted call) and are killed
at the same target milestones: when about a quarter, half and three quarters
of the requests have a finished draft (for three kills). The milestones are
approximate, because a kill lands a little after its target while in-flight
drafts finish. A kill is skipped if drafting is already over. The report
compares every observed kill point with its target against a declared
tolerance (``MILESTONE_TOLERANCE``), and only calls the billed-call counts
roughly comparable when both arms took every kill within it.

Zero lost requests, zero duplicate notices and on-time escalations are
observations from this simulation, not guarantees.

Temporal arm: Temporal's time-skipping test server. Workers are shut down
mid-flight and replaced. A simulated reviewer then decides about 80% of
requests at once and leaves the rest alone, and the test server skips
ahead through the 72-hour and 7-day windows so the escalations and missed
deadlines actually fire.

Naive arm: the asyncio pipeline in ``ontheclock.naive``, cancelled and
restarted the same number of times.

Writes evals/results/chaos.json and chaos.md. Spend figures come from the
simulated model's token estimates at list price, not from real API calls.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from temporalio.client import WorkflowUpdateFailedError
from temporalio.testing import WorkflowEnvironment

from ontheclock import clocks
from ontheclock.activities import ReviewActivities
from ontheclock.evaluation import load_cases
from ontheclock.ledger import Ledger
from ontheclock.models import PARequest, ReviewerDecision
from ontheclock.naive import NaivePipeline, run_with_crashes
from ontheclock.simllm import SimConfig, SimulatedModel
from ontheclock.worker import build_worker
from ontheclock.workflows import PriorAuthReview

OUT = Path(__file__).resolve().parent / "results"


def make_requests(n: int, received_at: datetime, prefix: str) -> list[PARequest]:
    cases = load_cases()
    reqs = []
    for i in range(n):
        c = cases[i % len(cases)]
        reqs.append(
            PARequest(
                request_id=f"{prefix}-{i:03d}-{c['case_id']}",
                service=c["service"],
                urgency=c["urgency"],
                received_at=clocks.fmt_ts(received_at),
                note=c["note"],
            )
        )
    return reqs


def reviewer_decision(status: dict) -> ReviewerDecision:
    """A stand-in for the clinician. Real reviewers read the chart."""
    if status["documentation_complete"]:
        return ReviewerDecision("sim-reviewer", "approve", "criteria documented")
    missing = ", ".join(status["missing"])
    return ReviewerDecision(
        "sim-reviewer", "deny", f"Documentation does not show these criteria: {missing}"
    )


def milestone_tolerance(n: int) -> int:
    """How far, in finished drafts, an observed kill may land from its target."""
    return max(2, math.ceil(0.05 * n))


def kill_points(n: int, crashes: int) -> list[int]:
    """Finished-draft counts at which to kill: evenly spaced through the run."""
    return [round(n * (k + 1) / (crashes + 1)) for k in range(crashes)]


async def wait_for_drafts(ledger: Ledger, target: int, n: int, timeout: float = 300) -> bool:
    """Wait until ``target`` requests have a finished draft.

    Returns False, meaning skip this kill, once every request is drafted.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        done = ledger.requests_with_finished_draft()
        if done >= n:
            return False
        if done >= target:
            return True
        await asyncio.sleep(0.01)
    raise TimeoutError(f"drafting stalled before {target} of {n} requests")


async def temporal_arm(n: int, crashes: int, seed: int, workdir: Path) -> dict:
    ledger = Ledger(workdir / "temporal.db")
    acts = ReviewActivities(SimulatedModel(SimConfig(seed=seed)), ledger)
    async with await WorkflowEnvironment.start_time_skipping() as env:
        queue = f"chaos-{uuid.uuid4().hex[:8]}"
        start = await env.get_current_time()
        reqs = make_requests(n, start, "t")
        worker = build_worker(env.client, acts, queue, max_cached_workflows=0)
        runner = asyncio.create_task(worker.run())
        handles = [
            await env.client.start_workflow(
                PriorAuthReview.run, r, id=r.request_id, task_queue=queue
            )
            for r in reqs
        ]
        worker_restarts = 0
        killed_at: list[int] = []
        for target in kill_points(n, crashes):
            if not await wait_for_drafts(ledger, target, n):
                break
            killed_at.append(ledger.requests_with_finished_draft())
            await worker.shutdown()
            await runner
            worker = build_worker(env.client, acts, queue, max_cached_workflows=0)
            runner = asyncio.create_task(worker.run())
            worker_restarts += 1

        # Wait (real time) until every request is with a reviewer.
        statuses: dict[str, dict] = {}
        for _ in range(600):
            for h in handles:
                if h.id not in statuses:
                    s = await h.query(PriorAuthReview.status)
                    if s["phase"] == "awaiting_review":
                        statuses[h.id] = s
            if len(statuses) == len(handles):
                break
            await asyncio.sleep(0.5)

        # One bad decision to show the validator: a denial with no reason.
        rejected_bad_update = False
        try:
            await handles[0].execute_update(
                PriorAuthReview.submit_decision, ReviewerDecision("sim-reviewer", "deny", "")
            )
        except WorkflowUpdateFailedError:
            rejected_bad_update = True

        decided_ids = set()
        for i, h in enumerate(handles):
            if i % 5 != 4 and h.id in statuses:  # leave every fifth request undecided
                await h.execute_update(
                    PriorAuthReview.submit_decision, reviewer_decision(statuses[h.id])
                )
                decided_ids.add(h.id)

        # One result at a time: each result() call unlocks time skipping on the
        # test server, and 48 concurrent unlock/lock calls crash it.
        outcomes = [await h.result() for h in handles]
        await worker.shutdown()
        await runner

    by_id = {o.request_id: o for o in outcomes}
    notices = [x for x in ledger.outbox() if x["kind"] not in ("outcome",)]
    timing_errors = []
    for x in notices:
        kind = x["kind"]
        if kind in ("assigned",):
            continue
        req = next(r for r in reqs if r.request_id == x["request_id"])
        received = clocks.parse_ts(req.received_at)
        if kind == "missed":
            expected = clocks.due_at(received, req.urgency)
        else:
            expected = dict(
                (lvl, at) for at, lvl in clocks.escalation_schedule(received, req.urgency)
            )[kind]
        actual = clocks.parse_ts(x["payload"]["at"])
        if abs((actual - expected).total_seconds()) > 60:
            timing_errors.append(
                {"key": x["key"], "expected": str(expected), "actual": str(actual)}
            )

    undecided = [r.request_id for r in reqs if r.request_id not in decided_ids]
    return {
        "requests": n,
        "worker_restarts": worker_restarts,
        "killed_at_drafts": killed_at,
        "outcomes_returned": len(outcomes),
        "requests_lost": n - len(by_id),
        "decided": sum(o.state == "decided" for o in outcomes),
        "deadline_missed": sum(o.state == "deadline_missed" for o in outcomes),
        "decided_by_reviewer_matches": all(by_id[i].state == "decided" for i in decided_ids),
        "undecided_all_escalated_4x": all(
            by_id[i].escalations == ["halfway", "at_risk", "final_warning", "missed"]
            for i in undecided
        ),
        "auto_decisions": sum(
            o.verdict is not None and o.request_id not in decided_ids for o in outcomes
        ),
        "escalation_timing_errors": timing_errors,
        "bad_update_rejected": rejected_bad_update,
        "ledger": ledger.totals(),
    }


async def naive_arm(n: int, crashes: int, seed: int, workdir: Path) -> dict:
    ledger = Ledger(workdir / "naive.db")
    pipe = NaivePipeline(SimulatedModel(SimConfig(seed=seed)), ledger, workdir / "done.json")
    reqs = make_requests(n, datetime.now().astimezone(), "n")
    points = kill_points(n, crashes)
    killed_at: list[int] = []

    async def wait_for_kill(k: int) -> bool:
        if not await wait_for_drafts(ledger, points[k], n):
            return False
        killed_at.append(ledger.requests_with_finished_draft())
        return True

    restarts = await run_with_crashes(pipe, reqs, crashes, seed, wait_for_kill=wait_for_kill)
    done = json.loads((workdir / "done.json").read_text())
    return {
        "requests": n,
        "restarts": restarts,
        "killed_at_drafts": killed_at,
        "requests_lost": n - len(done),
        "escalations": "not attempted (no durable timers)",
        "ledger": ledger.totals(),
    }


def milestone_check(targets: list[int], observed: list[int], tolerance: int) -> bool:
    """Every target was hit, each within the tolerance."""
    return len(observed) == len(targets) and all(
        abs(o - g) <= tolerance for o, g in zip(observed, targets, strict=True)
    )


def to_markdown(t: dict, nv: dict, targets: list[int]) -> str:
    tl, nl = t["ledger"], nv["ledger"]
    n = t["requests"]
    tol = milestone_tolerance(n)
    rows = [
        ("Requests", t["requests"], nv["requests"]),
        ("Kills while drafting", t["worker_restarts"], nv["restarts"]),
        (
            "Target milestones (requests drafted)",
            ", ".join(map(str, targets)) or "none",
            ", ".join(map(str, targets)) or "none",
        ),
        (
            "Requests drafted when each kill landed",
            ", ".join(map(str, t["killed_at_drafts"])) or "none",
            ", ".join(map(str, nv["killed_at_drafts"])) or "none",
        ),
        ("Requests lost", t["requests_lost"], nv["requests_lost"]),
        ("Billed drafting calls", tl["drafting_calls"], nl["drafting_calls"]),
        ("Extra billed calls beyond one per request", tl["extra_calls"], nl["extra_calls"]),
        ("Simulated spend (USD)", f"{tl['spend_usd']:.4f}", f"{nl['spend_usd']:.4f}"),
        (
            "Duplicate reviewer notices",
            tl["duplicate_notifications"],
            nl["duplicate_notifications"],
        ),
        (
            "Escalations on time",
            "yes"
            if not t["escalation_timing_errors"]
            else f"{len(t['escalation_timing_errors'])} late",
            "not attempted",
        ),
    ]
    out = ["| | Temporal workflow | Plain asyncio |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    t_ok = milestone_check(targets, t["killed_at_drafts"], tol)
    n_ok = milestone_check(targets, nv["killed_at_drafts"], tol)
    out += [
        "",
        f"Kills are aimed at approximate milestones and may land up to {tol} drafts "
        "from their target. "
        + (
            "Every kill in both arms landed within that tolerance, so the billed-call "
            "counts are roughly comparable."
            if t_ok and n_ok
            else "At least one kill missed its target by more than that, or was skipped, "
            "so the billed-call counts are not comparable."
        ),
        "",
        f"Temporal arm: {t['decided']} decided by the simulated reviewer, "
        f"{t['deadline_missed']} left undecided and recorded as missed deadlines "
        f"after halfway, at-risk and final-warning escalations "
        f"({'all four, on schedule' if t['undecided_all_escalated_4x'] and not t['escalation_timing_errors'] else 'see chaos.json'}). "
        f"Decisions made without a reviewer: {t['auto_decisions']}. "
        f"Denial with no reason rejected by the update validator: "
        f"{'yes' if t['bad_update_rejected'] else 'no'}.",
        "",
        "Lost requests, duplicate notices and escalation timing are what this one "
        "simulated run observed, not guarantees. Spend comes from simulated token "
        "estimates at list price.",
    ]
    return "\n".join(out) + "\n"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests", type=int, default=48)
    ap.add_argument("--crashes", type=int, default=3)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tdir, ndir = Path(tmp, "t"), Path(tmp, "n")
        tdir.mkdir()
        ndir.mkdir()
        t = await temporal_arm(args.requests, args.crashes, args.seed, tdir)
        nv = await naive_arm(args.requests, args.crashes, args.seed, ndir)
    OUT.mkdir(exist_ok=True)
    targets = kill_points(args.requests, args.crashes)
    result = {
        "args": vars(args),
        "targets": targets,
        "milestone_tolerance": milestone_tolerance(args.requests),
        "temporal": t,
        "naive": nv,
    }
    (OUT / "chaos.json").write_text(json.dumps(result, indent=2) + "\n")
    md = to_markdown(t, nv, targets)
    (OUT / "chaos.md").write_text(md)
    print(md)


if __name__ == "__main__":
    asyncio.run(main())
