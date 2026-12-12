import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from chaos_eval import kill_points, milestone_check, milestone_tolerance, to_markdown  # noqa: E402


def _arm(killed_at, calls, restarts_key):
    return {
        "requests": 48,
        restarts_key: len(killed_at),
        "killed_at_drafts": killed_at,
        "requests_lost": 0,
        "ledger": {
            "drafting_calls": calls,
            "extra_calls": calls - 48,
            "spend_usd": calls * 0.008,
            "duplicate_notifications": 0,
        },
        "escalation_timing_errors": [],
        "decided": 39,
        "deadline_missed": 9,
        "undecided_all_escalated_4x": True,
        "auto_decisions": 0,
        "bad_update_rejected": True,
    }


def test_tolerance_is_declared_and_scales_with_size():
    assert milestone_tolerance(48) == 3
    assert milestone_tolerance(10) == 2
    assert milestone_tolerance(200) == 10


def test_milestone_check_uses_observed_counts_not_just_kill_totals():
    targets = kill_points(48, 3)
    assert targets == [12, 24, 36]
    assert milestone_check(targets, [13, 24, 37], 3)
    assert not milestone_check(targets, [12, 24, 40], 3)  # one kill landed too late
    assert not milestone_check(targets, [12, 24], 3)  # one kill skipped


def test_report_calls_close_runs_roughly_comparable_and_says_observed():
    targets = kill_points(48, 3)
    md = to_markdown(
        _arm([12, 24, 37], 68, "worker_restarts"), _arm([13, 24, 36], 90, "restarts"), targets
    )
    assert "| Target milestones (requests drafted) | 12, 24, 36 | 12, 24, 36 |" in md
    assert "roughly comparable" in md
    assert "matched" not in md and "like for like" not in md
    assert "not guarantees" in md


def test_report_refuses_comparison_when_a_kill_is_far_off():
    targets = kill_points(48, 3)
    md = to_markdown(
        _arm([12, 24, 37], 68, "worker_restarts"), _arm([12, 31, 36], 90, "restarts"), targets
    )
    assert "not comparable" in md
