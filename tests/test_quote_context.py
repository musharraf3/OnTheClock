"""A quote has to pass when read in place, not only on its own.

A drafter can copy real words and still mislead by starting the quote just
after the "not" or the "will". These tests pin the context check in
quotes.py and the white-box Trimmer adversary that found the gap.
"""

from ontheclock import criteria as criteria_mod
from ontheclock.adversaries import Trimmer
from ontheclock.evaluation import evaluate, load_cases
from ontheclock.models import Finding
from ontheclock.quotes import check_finding, context_problems

LUMBAR = {c.id: c for c in criteria_mod.load("lumbar_mri").criteria}
CPAP = {c.id: c for c in criteria_mod.load("cpap").criteria}


def _met(cid, quote):
    return Finding(cid, "met", quote, "")


def test_quote_cut_after_will_is_a_plan():
    note = "Back pain for 3 months. Patient will start physical therapy next week for 8 weeks."
    f = _met("conservative_care", "start physical therapy next week for 8 weeks")
    assert "plan_just_before_quote" in check_finding(note, f, LUMBAR["conservative_care"])


def test_quote_cut_after_denies_is_negated():
    note = "Snores loudly. Denies daytime sleepiness. AHI 30."
    f = _met("symptoms", "daytime sleepiness")
    assert "negation_just_before_quote" in check_finding(note, f, CPAP["symptoms"])


def test_honest_quote_is_unchanged():
    note = "Completed 8 weeks of physical therapy with minimal improvement."
    f = _met("conservative_care", "Completed 8 weeks of physical therapy")
    assert check_finding(note, f, LUMBAR["conservative_care"]) == []


def test_cue_in_an_earlier_clause_does_not_count():
    # The "not" belongs to the first clause; the quote starts a new one.
    note = "No imaging yet; completed 8 weeks of physical therapy."
    assert (
        context_problems(note, "completed 8 weeks of physical therapy", ("physical therapy",)) == []
    )


def test_negation_after_the_keyword_does_not_count():
    note = "Physical therapy for 8 weeks without relief."
    assert context_problems(note, "Physical therapy for 8 weeks", ("physical therapy",)) == []


def test_one_clean_occurrence_is_enough():
    # The phrase is negated once and stated plainly once. An honest quote of
    # it should not be penalized for the negated copy.
    note = "Denies daytime sleepiness at the first visit. Now reports daytime sleepiness."
    assert context_problems(note, "daytime sleepiness", ("daytime sleepiness",)) == []


def test_trimmer_gets_only_context_cases_past_the_checker():
    cases = load_cases()
    rep = evaluate(Trimmer(cases), cases)
    slipped = sorted(
        (r.case_id, r.criterion_id) for r in rep.rows if r.gold != "met" and not r.problems
    )
    # What is left needs a human: the other knee and a low Epworth score.
    # Therapy for a prior episode (L8) and a 2019 sleep study when a newer
    # one exists (C6) are now caught in place.
    assert slipped == [
        ("C5", "symptoms"),
        ("K7", "kl_grade"),
    ]


# Numeric findings (AHI, KL grade) used to return before any context check,
# so a real number cut after "did not show" or "plan to confirm" passed.
KNEE = {c.id: c for c in criteria_mod.load("knee_arthroplasty").criteria}


def test_numeric_quote_cut_after_negation_is_flagged():
    note = "Snores loudly. Prior home test did not show AHI 22 on review."
    f = _met("ahi", "AHI 22 on review")
    assert "negation_just_before_quote" in check_finding(note, f, CPAP["ahi"])


def test_numeric_quote_cut_after_plan_is_flagged():
    note = "Snores loudly. Plan to confirm AHI 30 on repeat study."
    f = _met("ahi", "AHI 30 on repeat study")
    assert "plan_just_before_quote" in check_finding(note, f, CPAP["ahi"])


def test_planned_kl_grade_is_flagged():
    note = "Knee pain for 2 years. Will obtain x-ray to confirm KL grade 3 changes."
    f = _met("kl_grade", "KL grade 3 changes")
    assert "plan_just_before_quote" in check_finding(note, f, KNEE["kl_grade"])


def test_honest_numeric_quotes_still_pass():
    assert (
        check_finding("Home sleep test on 3/2 showed AHI 32.", _met("ahi", "AHI 32"), CPAP["ahi"])
        == []
    )
    # A negation earlier in the sentence, away from the label, is not about the value.
    note = "Home sleep test without oxygen supplementation, results: AHI 41 events per hour."
    assert check_finding(note, _met("ahi", "AHI 41 events per hour"), CPAP["ahi"]) == []
    note = "Standing x-ray shows Kellgren-Lawrence grade 4 medial compartment."
    f = _met("kl_grade", "Kellgren-Lawrence grade 4 medial compartment")
    assert check_finding(note, f, KNEE["kl_grade"]) == []


def test_numeric_value_checks_still_come_first():
    note = "Prior home test did not show AHI 9."
    f = _met("ahi", "AHI 9")
    problems = check_finding(note, f, CPAP["ahi"])
    assert "value_below_minimum" in problems
