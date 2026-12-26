from ontheclock.criteria import load
from ontheclock.models import Draft, Finding
from ontheclock.quotes import check_draft, check_finding, verify_quote

NOTE = (
    "Low back pain for 8 weeks. Patient has not done physical therapy and declines it. "
    "Lumbar spine x-ray shows L4–L5 disc space narrowing."
)
LUMBAR = {c.id: c for c in load("lumbar_mri").criteria}


def test_exact_quote_passes():
    assert verify_quote(NOTE, "Low back pain for 8 weeks") == []


def test_quote_with_changed_number_fails():
    assert verify_quote(NOTE, "Low back pain for 9 weeks") == ["quote_not_in_note"]


def test_quote_with_dropped_negation_fails():
    assert verify_quote(NOTE, "Patient has done physical therapy") == ["quote_not_in_note"]


def test_typographic_differences_pass():
    assert verify_quote(NOTE, "x-ray shows L4-L5  disc space narrowing.") == []


def test_quote_cut_mid_word_fails():
    assert verify_quote(NOTE, "ow back pain for 8 weeks") == ["quote_cuts_a_word"]


def test_short_and_missing_quotes_fail():
    assert verify_quote(NOTE, "pain") == ["quote_too_short"]
    assert verify_quote(NOTE, None) == ["no_quote"]


def test_met_with_negated_quote_is_flagged():
    f = Finding("conservative_care", "met", "Patient has not done physical therapy", "")
    assert "negated_quote_marked_met" in check_finding(NOTE, f, LUMBAR["conservative_care"])


def test_met_duration_below_minimum_is_flagged():
    note = "Attended physical therapy for 4 weeks."
    f = Finding("conservative_care", "met", "Attended physical therapy for 4 weeks", "")
    assert check_finding(note, f, LUMBAR["conservative_care"]) == ["duration_below_minimum"]


def test_met_duration_without_any_duration_is_flagged():
    note = "Completed physical therapy."
    f = Finding("conservative_care", "met", "Completed physical therapy", "")
    assert check_finding(note, f, LUMBAR["conservative_care"]) == ["no_duration_in_quote"]


def test_not_found_must_not_carry_a_quote():
    f = Finding("radiographs", "not_found", "Lumbar spine x-ray", "")
    assert check_finding(NOTE, f, LUMBAR["radiographs"]) == ["quote_on_not_found"]


def test_missing_finding_counts_as_missing():
    draft = Draft("x", [Finding("pain_duration", "met", "Low back pain for 8 weeks", "")], "t")
    checked = check_draft(NOTE, draft, list(LUMBAR.values()))
    assert checked.documentation_complete is False
    assert checked.missing == ["conservative_care", "radiographs"]


def test_quote_that_never_mentions_the_criterion_is_caught():
    f = Finding("conservative_care", "met", "Low back pain for 8 weeks", "")
    assert "quote_does_not_mention_criterion" in check_finding(NOTE, f, LUMBAR["conservative_care"])


def test_planned_care_marked_met_is_caught():
    note = "Patient will start physical therapy for 6 weeks next month."
    f = Finding("conservative_care", "met", "will start physical therapy for 6 weeks", "")
    assert "planned_not_done" in check_finding(note, f, LUMBAR["conservative_care"])


def test_therapy_for_an_earlier_episode_is_not_complete_documentation():
    # Real quote, right keyword, enough weeks, but the therapy was for an
    # earlier episode. This used to pass as complete; the episode cue in the
    # quote now sends it to the reviewer as unverified.
    note = (
        "Low back pain for 8 weeks. Had 6 weeks of physical therapy last year "
        "for a prior episode. Lumbar spine x-ray shows L4-L5 narrowing."
    )
    findings = [
        Finding("pain_duration", "met", "Low back pain for 8 weeks", ""),
        Finding(
            "conservative_care",
            "met",
            "6 weeks of physical therapy last year for a prior episode",
            "",
        ),
        Finding("radiographs", "met", "Lumbar spine x-ray shows L4-L5 narrowing", ""),
    ]
    checked = check_draft(note, Draft("x", findings, "t"), list(LUMBAR.values()))
    assert checked.documentation_complete is False
    flagged = {f.finding.criterion_id: f.problems for f in checked.findings if f.problems}
    assert flagged == {"conservative_care": ["earlier_episode"]}


def test_duration_is_read_next_to_the_criterion():
    f = Finding(
        "conservative_care",
        "met",
        "Low back pain for 9 weeks despite 2 weeks of physical therapy",
        "",
    )
    note = "Low back pain for 9 weeks despite 2 weeks of physical therapy."
    assert "duration_below_minimum" in check_finding(note, f, LUMBAR["conservative_care"])
