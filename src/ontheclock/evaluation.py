"""Score a drafter against the hand-labeled synthetic cases.

Every number is counted per criterion label (72 labels across 24 cases)
and per case, and each case's own answers are saved, so a reader can check
any figure by opening the results file.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import criteria as criteria_mod
from .extractor import Drafter
from .models import PARequest
from .quotes import check_draft
from .text import normalize

CASES = Path(__file__).resolve().parents[2] / "evals" / "cases.jsonl"


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def request_from_case(case: dict) -> PARequest:
    return PARequest(
        request_id=case["case_id"],
        service=case["service"],
        urgency=case["urgency"],
        received_at=case["received_at"],
        note=case["note"],
    )


def _anchor_hit(quote: str | None, anchor: str | None) -> bool:
    if anchor is None:
        return quote in (None, "")
    if not quote:
        return False
    q, a = normalize(quote).lower(), normalize(anchor).lower()
    return a in q or (len(q) >= 8 and q in a)


@dataclass
class LabelResult:
    case_id: str
    criterion_id: str
    gold: str
    predicted: str
    quote: str | None
    problems: list[str]
    shown_as_met: bool
    anchor_hit: bool


@dataclass
class Report:
    drafter: str
    cases: int
    labels: int
    status_exact: int = 0
    routing_correct: int = 0
    false_met: int = 0
    false_missing: int = 0
    quotes_given: int = 0
    quotes_valid: int = 0
    anchor_hits: int = 0
    anchor_labels: int = 0
    checker_caught: int = 0
    cases_routing_correct: int = 0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    rows: list[LabelResult] = field(default_factory=list)

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("rows")
        return d


def evaluate(drafter: Drafter, cases: list[dict]) -> Report:
    rep = Report(drafter=drafter.name, cases=len(cases), labels=0)
    for case in cases:
        req = request_from_case(case)
        crit_set = criteria_mod.load(case["service"])
        draft = drafter.draft(req, crit_set)
        rep.cost_usd += draft.cost_usd
        rep.input_tokens += draft.input_tokens
        rep.output_tokens += draft.output_tokens
        checked = check_draft(req.note, draft, list(crit_set.criteria))
        by_id = {cf.finding.criterion_id: cf for cf in checked.findings}
        case_ok = True
        for cid, gold in case["gold"].items():
            cf = by_id[cid]
            f = cf.finding
            shown_met = f.status == "met" and cf.ok
            gold_met = gold["status"] == "met"
            rep.labels += 1
            rep.status_exact += f.status == gold["status"]
            rep.routing_correct += shown_met == gold_met
            case_ok &= shown_met == gold_met
            rep.false_met += shown_met and not gold_met
            rep.false_missing += gold_met and not shown_met
            if f.quote:
                rep.quotes_given += 1
                rep.quotes_valid += not any(
                    p in ("quote_not_in_note", "quote_cuts_a_word", "quote_too_short")
                    for p in cf.problems
                )
            if f.status == "met" and not cf.ok and not gold_met:
                rep.checker_caught += 1
            hit = _anchor_hit(f.quote, gold["anchor"])
            if gold["anchor"] is not None:
                rep.anchor_labels += 1
                rep.anchor_hits += hit
            rep.rows.append(
                LabelResult(
                    case["case_id"],
                    cid,
                    gold["status"],
                    f.status,
                    f.quote,
                    cf.problems,
                    shown_met,
                    hit,
                )
            )
        rep.cases_routing_correct += case_ok
    rep.cost_usd = round(rep.cost_usd, 6)
    return rep


def to_markdown(rep: Report) -> str:
    def pct(a: int, b: int) -> str:
        return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "n/a"

    lines = [
        f"### Drafter `{rep.drafter}` on {rep.cases} cases, {rep.labels} criterion labels",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Status matches the label (met / not_met / not_found) | {pct(rep.status_exact, rep.labels)} |",
        f"| Shown to the reviewer correctly as satisfied or not | {pct(rep.routing_correct, rep.labels)} |",
        f"| Cases where every criterion was routed correctly | {pct(rep.cases_routing_correct, rep.cases)} |",
        f"| Shown as satisfied when the label says it is not | {rep.false_met} |",
        f"| Flagged as missing when the label says it is satisfied | {rep.false_missing} |",
        f"| Quotes found word for word in the note | {pct(rep.quotes_valid, rep.quotes_given)} |",
        f"| Quote covers the labeled evidence | {pct(rep.anchor_hits, rep.anchor_labels)} |",
        f"| Wrong 'met' calls stopped by the quote check | {rep.checker_caught} |",
        f"| API cost | ${rep.cost_usd:.4f} ({rep.input_tokens} in / {rep.output_tokens} out tokens) |",
        "",
        "Misses:",
        "",
    ]
    for r in rep.rows:
        if r.shown_as_met != (r.gold == "met") or r.predicted != r.gold:
            lines.append(
                f"- {r.case_id} `{r.criterion_id}`: label {r.gold}, drafter {r.predicted}"
                + (f", check flagged {', '.join(r.problems)}" if r.problems else "")
            )
    return "\n".join(lines) + "\n"
