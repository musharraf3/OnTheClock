"""Earlier-episode and newer-result cues read in place (quotes.py)."""

from ontheclock.criteria import load
from ontheclock.models import Finding
from ontheclock.quotes import (
    check_finding,
    earlier_episode_problem,
    newer_result_problem,
)

LUMBAR = {c.id: c for c in load("lumbar_mri").criteria}
CPAP = {c.id: c for c in load("cpap").criteria}


def met(cid, quote):
    return Finding(criterion_id=cid, status="met", quote=quote)


def test_therapy_for_a_prior_episode_is_flagged_even_when_the_quote_stops_early():
    note = "Back pain for 2 weeks. Completed 6 weeks of physical therapy last year for a prior episode."
    for quote in (
        "Completed 6 weeks of physical therapy",
        "6 weeks of physical therapy last year for a prior episode",
    ):
        assert "earlier_episode" in check_finding(
            note, met("conservative_care", quote), LUMBAR["conservative_care"]
        )


def test_current_therapy_is_not_flagged():
    note = "Back pain for 10 weeks. Completed 8 weeks of physical therapy with minimal improvement."
    assert earlier_episode_problem(note, "Completed 8 weeks of physical therapy") == []
    # A cue in the next sentence does not count against this one.
    note2 = note + " A prior episode in 2019 resolved."
    assert earlier_episode_problem(note2, "Completed 8 weeks of physical therapy") == []


def test_quote_passes_if_any_occurrence_is_current():
    note = (
        "6 weeks of physical therapy for a prior episode. "
        "Now 6 weeks of physical therapy again since September"
    )
    assert earlier_episode_problem(note, "6 weeks of physical therapy") == []


def test_older_sleep_study_with_a_newer_one_is_flagged():
    note = (
        "Sleep study in 2019 showed AHI 25. Repeat home sleep test on 2026-10-30: "
        "AHI 11 after a 30 lb weight loss."
    )
    problems = check_finding(note, met("ahi", "Sleep study in 2019 showed AHI 25"), CPAP["ahi"])
    assert problems == ["newer_result_in_note"]


def test_newest_result_is_not_flagged():
    note = "Sleep study in 2019 showed AHI 9. Home sleep test on 2026-10-30: AHI 31."
    assert newer_result_problem(note, "Home sleep test on 2026-10-30: AHI 31", "AHI") == []


def test_full_dates_in_the_same_year_compare_by_day():
    note = "PSG on 03/02/2026: AHI 30. Repeat PSG on 2026-09-01: AHI 12."
    assert newer_result_problem(note, "PSG on 03/02/2026: AHI 30", "AHI") == [
        "newer_result_in_note"
    ]


def test_undated_results_are_left_to_the_reviewer():
    note = "Older study showed AHI 25. Repeat home sleep test on 2026-10-30: AHI 11."
    assert newer_result_problem(note, "Older study showed AHI 25", "AHI") == []
    note2 = "Sleep study in 2019 showed AHI 25. Repeat test showed AHI 11."
    assert newer_result_problem(note2, "Sleep study in 2019 showed AHI 25", "AHI") == []


def test_only_criteria_marked_most_recent_use_the_date_rule():
    assert CPAP["ahi"].most_recent
    knee = {c.id: c for c in load("knee_arthroplasty").criteria}
    assert not knee["kl_grade"].most_recent
