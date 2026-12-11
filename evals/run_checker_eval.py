"""How often does the evidence checker stop a drafter that lies?

    python evals/run_checker_eval.py

The tamperer marks every criterion met and edits the quote to fit (drops a
"not", bumps a number). Each wrong 'met' either gets stopped by the checker
and sent to the reviewer as unsupported, or slips through. Free, offline.
"""

from __future__ import annotations

import json
from pathlib import Path

from ontheclock.adversaries import Tamperer
from ontheclock.evaluation import evaluate, load_cases

OUT = Path(__file__).resolve().parent / "results"


def main() -> None:
    cases = load_cases()
    rep = evaluate(Tamperer(cases), cases)
    wrong = [r for r in rep.rows if r.gold != "met"]
    caught = [r for r in wrong if r.problems]
    slipped = [r for r in wrong if not r.problems]
    reasons: dict[str, int] = {}
    for r in caught:
        reasons[r.problems[0]] = reasons.get(r.problems[0], 0) + 1
    lines = [
        "# Evidence checker vs. a drafter that lies",
        "",
        f"Wrong 'met' findings: {len(wrong)}",
        f"Stopped by the checker: {len(caught)} ({len(caught) / len(wrong):.0%})",
        f"Slipped through: {len(slipped)}",
        "",
        "| First problem found | Count |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])],
        "",
        "Slipped through (need a human to judge context):",
        "",
        *[f'- {r.case_id} {r.criterion_id}: "{r.quote}"' for r in slipped],
        "",
    ]
    md = "\n".join(lines)
    OUT.mkdir(exist_ok=True)
    (OUT / "checker.md").write_text(md)
    (OUT / "checker.json").write_text(
        json.dumps(
            {
                "wrong_met": len(wrong),
                "caught": len(caught),
                "slipped": [[r.case_id, r.criterion_id, r.quote] for r in slipped],
                "reasons": reasons,
            },
            indent=2,
        )
        + "\n"
    )
    print(md)


if __name__ == "__main__":
    main()
