"""Worker wiring, shared by the CLI, the tests and the chaos eval."""

from __future__ import annotations

import argparse
import asyncio
from datetime import timedelta
from pathlib import Path

from temporalio.client import Client
from temporalio.worker import Worker

from .activities import ReviewActivities
from .ledger import Ledger
from .simllm import SimulatedModel
from .workflows import PriorAuthReview

TASK_QUEUE = "prior-auth-review"


def build_worker(
    client: Client,
    activities: ReviewActivities,
    task_queue: str = TASK_QUEUE,
    max_concurrent_activities: int = 16,
    max_cached_workflows: int | None = None,
):
    """Build the review worker.

    ``max_cached_workflows=0`` turns off sticky task queues, so a replacement
    worker picks up tasks and queries at once instead of waiting for the old
    worker's sticky queue to time out. Tests that kill a worker use it.
    """
    extra = {} if max_cached_workflows is None else {"max_cached_workflows": max_cached_workflows}
    return Worker(
        client,
        task_queue=task_queue,
        workflows=[PriorAuthReview],
        activities=[
            activities.draft_review,
            activities.check_evidence,
            activities.send_notice,
            activities.record_outcome,
        ],
        graceful_shutdown_timeout=timedelta(seconds=0),
        max_concurrent_activities=max_concurrent_activities,
        **extra,
    )


async def main() -> None:
    ap = argparse.ArgumentParser(description="Run a worker against a Temporal server.")
    ap.add_argument("--address", default="localhost:7233")
    ap.add_argument("--ledger", default="ontheclock.db")
    ap.add_argument("--live", action="store_true", help="draft with Claude (paid)")
    args = ap.parse_args()

    if args.live:
        from .extractor import LiveModel

        model = LiveModel()
    else:
        model = SimulatedModel()
    client = await Client.connect(args.address)
    acts = ReviewActivities(model, Ledger(Path(args.ledger)))
    print(f"worker on {args.address}, queue {TASK_QUEUE}, drafter {model.name}")
    await build_worker(client, acts).run()


if __name__ == "__main__":
    asyncio.run(main())
