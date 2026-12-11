"""Run the drafter eval.

    python evals/run_drafter_eval.py                 # offline rule drafter, free
    ONTHECLOCK_LIVE=1 python evals/run_drafter_eval.py --live   # Claude, paid

Writes evals/results/<drafter>.json and .md.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from ontheclock.evaluation import evaluate, load_cases, to_markdown
from ontheclock.extractor import ClaudeDrafter, RuleDrafter

OUT = Path(__file__).resolve().parent / "results"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="use the Claude drafter (paid)")
    ap.add_argument("--effort", default="medium")
    args = ap.parse_args()

    drafter = ClaudeDrafter(effort=args.effort) if args.live else RuleDrafter()
    rep = evaluate(drafter, load_cases())
    OUT.mkdir(exist_ok=True)
    stem = drafter.name.replace(":", "_")
    (OUT / f"{stem}.json").write_text(
        json.dumps({"summary": rep.summary(), "rows": [asdict(r) for r in rep.rows]}, indent=2)
        + "\n"
    )
    md = to_markdown(rep)
    (OUT / f"{stem}.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
