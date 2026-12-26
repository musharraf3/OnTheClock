"""How often does the evidence checker stop a drafter that lies?

    python evals/run_checker_eval.py

The tamperer marks every criterion met and edits the quote to fit (drops a
"not", bumps a number). Each wrong 'met' either gets stopped by the checker
and sent to the reviewer as unsupported, or slips through. Free, offline.

The trimmer is the harder liar: it never edits a word, it searches the note
for any real span the checker accepts (for example the part of "has not
done physical therapy" after the "not"). It is white-box, so it measures
the most a drafter can get past the checker with the note's own words.
"""

from __future__ import annotations

import json
from pathlib import Path

from ontheclock.adversaries import Tamperer, Trimmer
from ontheclock.evaluation import evaluate, load_cases

OUT = Path(__file__).resolve().parent / "results"


def _trimmer_section(cases: list[dict]) -> tuple[list[str], dict]:
    rep = evaluate(Trimmer(cases), cases)
    wrong = [r for r in rep.rows if r.gold != "met"]
    slipped = [r for r in wrong if not r.problems]
    lines = [
        "## Against a drafter that only quotes real words",
        "",
        "The trimmer never edits a word. It tries every span of every sentence",
        "in the note and keeps the first one the checker accepts as met.",
        "",
        f"Wrong 'met' findings: {len(wrong)}",
        f"Stopped by the checker: {len(wrong) - len(slipped)}"
        f" ({(len(wrong) - len(slipped)) / len(wrong):.0%})",
        f"Slipped through: {len(slipped)}",
        "",
        "Before the checker read the words just before a quote in the note, 6",
        'slipped, including "start PT next week for 6 weeks" (cut after "will")',
        'and quotes cut after a "denies". What still slips is context a string',
        "check can't judge:",
        "",
        *[f'- {r.case_id} {r.criterion_id}: "{r.quote}"' for r in slipped],
        "",
    ]
    data = {
        "wrong_met": len(wrong),
        "caught": len(wrong) - len(slipped),
        "slipped": [[r.case_id, r.criterion_id, r.quote] for r in slipped],
    }
    return lines, data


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
        *([f'- {r.case_id} {r.criterion_id}: "{r.quote}"' for r in slipped] or ["- none"]),
        "",
    ]
    trim_lines, trim_data = _trimmer_section(cases)
    lines += trim_lines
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
                "trimmer": trim_data,
            },
            indent=2,
        )
        + "\n"
    )
    print(md)


if __name__ == "__main__":
    main()
