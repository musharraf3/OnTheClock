import asyncio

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
