import asyncio
import json

from ontheclock.evaluation import load_cases, request_from_case
from ontheclock.ledger import Ledger
from ontheclock.naive import NaivePipeline, run_with_crashes
from ontheclock.simllm import SimConfig, SimulatedModel


def test_naive_pipeline_finishes_but_rebuys_in_flight_calls(tmp_path):
    reqs = [request_from_case(c) for c in load_cases()]
    led = Ledger(tmp_path / "n.db")
    model = SimulatedModel(SimConfig(latency_s=0.2, jitter_s=0.1, rate_limit_p=0.1, seed=3))
    pipe = NaivePipeline(model, led, tmp_path / "done.json", concurrency=8)
    restarts = asyncio.run(run_with_crashes(pipe, reqs, crashes=2, seed=3))
    t = led.totals()
    assert restarts >= 1
    assert t["requests_drafted"] == len(reqs)
    assert t["notifications"] == len(reqs)
    # Calls lost mid-flight are bought again, and so is any call that finished
    # just before a crash but was never marked done.
    assert t["extra_calls"] >= t["calls_lost_mid_flight"] > 0


def test_kills_can_land_at_chosen_points(tmp_path):
    ledger = Ledger(tmp_path / "l.db")
    pipe = NaivePipeline(
        SimulatedModel(SimConfig(latency_s=0.05, jitter_s=0.02, rate_limit_p=0.0, seed=5)),
        ledger,
        tmp_path / "done.json",
    )
    reqs = [request_from_case(c) for c in load_cases()]
    targets = [len(reqs) // 3, 2 * len(reqs) // 3]
    seen: list[int] = []

    async def wait_for_kill(k: int) -> bool:
        target = targets[k]
        while ledger.requests_with_finished_draft() < target:
            await asyncio.sleep(0.005)
        seen.append(ledger.requests_with_finished_draft())
        return True

    restarts = asyncio.run(run_with_crashes(pipe, reqs, 2, 1, wait_for_kill=wait_for_kill))
    assert restarts == 2
    assert seen[0] >= targets[0] and seen[1] >= targets[1]
    assert len(json.loads((tmp_path / "done.json").read_text())) == len(reqs)


def test_a_kill_after_drafting_is_over_is_skipped(tmp_path):
    ledger = Ledger(tmp_path / "l.db")
    pipe = NaivePipeline(
        SimulatedModel(SimConfig(latency_s=0.05, jitter_s=0.02, rate_limit_p=0.0, seed=5)),
        ledger,
        tmp_path / "done.json",
    )
    reqs = [request_from_case(c) for c in load_cases()]

    async def never(k: int) -> bool:
        await asyncio.sleep(3600)
        return True

    restarts = asyncio.run(run_with_crashes(pipe, reqs, 3, 1, wait_for_kill=never))
    assert restarts == 0
    assert len(json.loads((tmp_path / "done.json").read_text())) == len(reqs)
