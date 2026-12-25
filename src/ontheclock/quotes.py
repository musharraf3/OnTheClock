"""Strict evidence check for drafted findings.

The rule is simple on purpose: a quote counts only if it appears in the
note word for word (after normalizing whitespace, quote marks and dashes),
starts and ends on word boundaries, and is long enough to mean something.
No fuzzy matching, so a quote with a changed number or a dropped "not"
fails instead of passing at 0.9 similarity.

On top of that, cheap consistency checks on every ``met`` finding catch the
common ways a drafter can mislead a reviewer with a real quote:

* the quote never mentions the criterion,
* it negates the criterion ("has not done physical therapy"),
* it describes a plan, not something done ("will start PT"),
* a duration or a value in it is below the criterion's minimum, or missing,
* the words just before it in the note negate it or make it a plan
  ("denies | daytime sleepiness", "will | start PT next week for 6 weeks"),
  so a quote cannot pass by being cut after the "not".

What no string check can catch is context: therapy for an earlier episode,
the other knee, an older sleep study. Those stay with the human reviewer.
"""

from __future__ import annotations

import re

from .criteria import Criterion
from .models import CheckedDraft, CheckedFinding, Draft, Finding
from .text import (
    FUTURE,
    NEGATION,
    duration_for_keyword,
    is_future,
    labeled_value,
    mentions_any,
    negates_keyword,
    normalize,
)

MIN_QUOTE_CHARS = 5  # "AHI 42" is a real quote; "PT" is not
LEAD_IN_WORDS = 6  # how far back in the note's clause to look for a cue
LABEL_NEGATION_WORDS = 3  # numeric criteria: a cue must sit right before the label


def _occurrences(note: str, quote: str) -> list[int]:
    """Start offsets of ``quote`` in ``note`` that sit on word boundaries.

    Both arguments are already normalized.
    """
    out = []
    start = note.find(quote)
    while start >= 0:
        end = start + len(quote)
        before_ok = start == 0 or not note[start - 1].isalnum()
        after_ok = end == len(note) or not note[end].isalnum()
        if before_ok and after_ok:
            out.append(start)
        start = note.find(quote, start + 1)
    return out


def _lead_in(note: str, start: int) -> str:
    """The last few words before ``start`` in the same clause of the note."""
    clause = re.split(r"[.;:]", note[:start])[-1]
    return " ".join(clause.split()[-LEAD_IN_WORDS:])


def _negates_label(text: str, label_pattern: str) -> bool:
    """True when a negation cue sits in the few words right before the label.

    Numeric criteria have no keywords, only a label such as "AHI". Anchoring
    on the label, with a short window, keeps "test without oxygen showed
    AHI 41" clean while "did not show AHI 22" is caught.
    """
    for m in re.finditer(label_pattern, text, re.IGNORECASE):
        clause = re.split(r"[.;:]", text[: m.start()])[-1]
        if NEGATION.search(" ".join(clause.split()[-LABEL_NEGATION_WORDS:])):
            return True
    return False


def context_problems(
    note: str,
    quote: str,
    keywords: tuple[str, ...],
    label_pattern: str | None = None,
) -> list[str]:
    """Problems that only show up when the quote is read in place.

    A quote is judged at each place it occurs in the note; it passes if any
    occurrence is clean, so an honest quote of a phrase the note also
    negates elsewhere is not penalized. Numeric criteria pass
    ``label_pattern`` instead of keywords.
    """
    n, q = normalize(note), normalize(quote).rstrip(".;")
    found: list[str] = []
    for start in _occurrences(n, q):
        lead = _lead_in(n, start)
        here = []
        if label_pattern and not keywords:
            negated = (
                lead
                and _negates_label(lead + " " + q, label_pattern)
                and not _negates_label(q, label_pattern)
            )
        else:
            negated = (
                lead
                and negates_keyword(lead + " " + q, keywords)
                and not negates_keyword(q, keywords)
            )
        if negated:
            here.append("negation_just_before_quote")
        if lead and FUTURE.search(lead):
            here.append("plan_just_before_quote")
        if not here:
            return []
        found = found or here
    return found


def verify_quote(note: str, quote: str | None) -> list[str]:
    if quote is None or not quote.strip():
        return ["no_quote"]
    q = normalize(quote).rstrip(".;")
    n = normalize(note)
    if len(q) < MIN_QUOTE_CHARS:
        return ["quote_too_short"]
    start = n.find(q)
    if start < 0:
        return ["quote_not_in_note"]
    while start >= 0:
        end = start + len(q)
        before_ok = start == 0 or not n[start - 1].isalnum()
        after_ok = end == len(n) or not n[end].isalnum()
        if before_ok and after_ok:
            return []
        start = n.find(q, start + 1)
    return ["quote_cuts_a_word"]


def check_finding(note: str, finding: Finding, criterion: Criterion) -> list[str]:
    if finding.criterion_id != criterion.id:
        return ["criterion_mismatch"]
    if finding.status == "not_found":
        return [] if finding.quote in (None, "") else ["quote_on_not_found"]

    problems = verify_quote(note, finding.quote)
    if problems:
        return problems

    quote = finding.quote or ""
    if finding.status == "met":
        if criterion.kind == "numeric_min":
            value = labeled_value(quote, criterion.label_pattern or "")
            if value is None:
                problems.append("no_value_in_quote")
            elif value < (criterion.min_value or 0):
                problems.append("value_below_minimum")
            # Same in-place reading as the other kinds: a real number cut
            # after "did not show" or "plan to confirm" is not evidence.
            problems.extend(
                p
                for p in context_problems(note, quote, criterion.keywords, criterion.label_pattern)
                if p not in problems
            )
            return problems
        if not mentions_any(quote, criterion.keywords):
            problems.append("quote_does_not_mention_criterion")
        if negates_keyword(quote, criterion.keywords):
            problems.append("negated_quote_marked_met")
        if is_future(quote):
            problems.append("planned_not_done")
        problems.extend(
            p for p in context_problems(note, quote, criterion.keywords) if p not in problems
        )
        if criterion.kind == "duration":
            weeks = duration_for_keyword(quote, criterion.keywords)
            if weeks is None:
                problems.append("no_duration_in_quote")
            elif weeks < (criterion.min_weeks or 0):
                problems.append("duration_below_minimum")
    return problems


def check_draft(note: str, draft: Draft, criteria: list[Criterion]) -> CheckedDraft:
    by_id = {f.criterion_id: f for f in draft.findings}
    checked: list[CheckedFinding] = []
    missing: list[str] = []
    for crit in criteria:
        f = by_id.get(crit.id)
        if f is None:
            f = Finding(crit.id, "not_found", None, "drafter returned nothing")
            checked.append(CheckedFinding(f, ["no_finding_returned"]))
            missing.append(crit.id)
            continue
        cf = CheckedFinding(f, check_finding(note, f, crit))
        checked.append(cf)
        if f.status != "met" or not cf.ok:
            missing.append(crit.id)
    return CheckedDraft(
        request_id=draft.request_id,
        findings=checked,
        documentation_complete=not missing,
        missing=missing,
    )
