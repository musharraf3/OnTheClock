"""The comparison: the same steps as a plain asyncio pipeline.

This is the pipeline most teams write first. It retries rate limits in a
loop, keeps progress in memory, and saves a "done" list only when a request
is fully handled. When the process dies, unfinished requests start over:
their drafting calls are bought again and their reviewer notices go out
again. It also has no durable timers, so it does not attempt the deadline
escalations at all.

It is deliberately simple. A careful team can add an answer cache, an
outbox and a timer store, and the README says so; the point of the
comparison is how much of that the workflow engine gives you.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from pathlib import Path

from . import criteria as criteria_mod
from .ledger import Ledger
from .models import PARequest
from .quotes import check_draft
from .simllm import RateLimited


class NaivePipeline:
    def __init__(self, model, ledger: Ledger, done_file: Path, concurrency: int = 16):
        self.model = model
        self.ledger = ledger
        self.done_file = done_file
        self.sem = asyncio.Semaphore(concurrency)

    def _done(self) -> set[str]:
        if self.done_file.exists():
            return set(json.loads(self.done_file.read_text()))
        return set()

    def _mark_done(self, request_id: str) -> None:
        done = self._done() | {request_id}
        self.done_file.write_text(json.dumps(sorted(done)))

    async def handle(self, req: PARequest) -> None:
        async with self.sem:
            crit = criteria_mod.load(req.service)
            key = f"{req.request_id}:draft"
            delay = 0.05
            while True:
                call_ids: list[int] = []
                try:
                    draft = await self.model.draft(
                        req,
                        crit,
                        on_billed=lambda c, ids=call_ids: ids.append(
                            self.ledger.start_call(key, req.request_id, c)
                        ),
                    )
                    for cid in call_ids:
                        self.ledger.finish_call(cid)
                    break
                except RateLimited:
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 1.0)
            checked = check_draft(req.note, draft, list(crit.criteria))
            self.ledger.send_always(
                f"{req.request_id}:assigned",
                req.request_id,
                "assigned",
                {"missing": checked.missing},
            )
            await asyncio.sleep(0)  # a crash can land between notice and bookkeeping
            self._mark_done(req.request_id)

    async def run(self, requests: list[PARequest]) -> None:
        done = self._done()
        await asyncio.gather(*(self.handle(r) for r in requests if r.request_id not in done))


async def run_with_crashes(
    pipeline: NaivePipeline,
    requests: list[PARequest],
    crashes: int,
    seed: int,
    wait_for_kill: Callable[[int], Awaitable[bool]] | None = None,
) -> int:
    """Run, killing the whole pipeline ``crashes`` times. Returns restarts done.

    By default each kill lands after a random 0.3 to 1.0 seconds. Pass
    ``wait_for_kill`` to choose the moment instead: it is awaited with the kill
    number (0, 1, ...) and returns False when that kill should not happen.
    """
    rng = random.Random(seed)
    restarts = 0
    for k in range(crashes):
        task = asyncio.create_task(pipeline.run(requests))
        if wait_for_kill is None:
            await asyncio.sleep(0.3 + rng.random() * 0.7)
        else:
            go = await _first(wait_for_kill(k), task)
            if not go:
                await task
                break
        if task.done():
            break
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        restarts += 1
    await pipeline.run(requests)
    return restarts


async def _first(waiter: Awaitable[bool], task: asyncio.Task) -> bool:
    """Wait for the kill point; False if the run finishes first."""
    w = asyncio.ensure_future(waiter)
    done, _ = await asyncio.wait({w, task}, return_when=asyncio.FIRST_COMPLETED)
    if w in done:
        return bool(w.result())
    w.cancel()
    return False


def dump(obj) -> dict:
    return asdict(obj)
