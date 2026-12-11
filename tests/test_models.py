from ontheclock.models import ReviewerDecision, decision_problems


def test_valid_approval():
    assert decision_problems(ReviewerDecision("rn-17", "approve"), "awaiting_review") == []


def test_denial_needs_specific_reason():
    d = ReviewerDecision("rn-17", "deny", "no")
    assert "a denial needs a specific reason" in decision_problems(d, "awaiting_review")
    d.reason = "Imaging criteria not met: no radiographs documented"
    assert decision_problems(d, "awaiting_review") == []


def test_reviewer_required_and_phase_enforced():
    d = ReviewerDecision(" ", "approve")
    problems = decision_problems(d, "drafting")
    assert "reviewer_id is required" in problems
    assert "not accepting decisions while drafting" in problems


def test_unknown_verdict_rejected():
    assert decision_problems(ReviewerDecision("rn", "pend"), "awaiting_review") == [
        "unknown verdict 'pend'"
    ]
