from datetime import datetime, timedelta, timezone

import pytest

from ontheclock import clocks

T0 = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


def test_windows_match_cms_0057_f():
    assert clocks.due_at(T0, "expedited") - T0 == timedelta(hours=72)
    assert clocks.due_at(T0, "standard") - T0 == timedelta(days=7)


def test_unknown_urgency_is_an_error():
    with pytest.raises(ValueError):
        clocks.due_at(T0, "routine")


def test_escalations_are_ordered_and_before_deadline():
    sched = clocks.escalation_schedule(T0, "standard")
    assert [lvl for _, lvl in sched] == ["halfway", "at_risk", "final_warning"]
    times = [at for at, _ in sched]
    assert times == sorted(times)
    assert times[0] - T0 == timedelta(days=3.5)
    assert all(t < clocks.due_at(T0, "standard") for t in times)


def test_late_start_fires_the_latest_missed_escalation_now():
    now = T0 + timedelta(hours=60)  # past 80% of the 72-hour window
    pending = clocks.pending_escalations(T0, "expedited", now)
    assert pending[0] == (now, "at_risk")
    assert [lvl for _, lvl in pending[1:]] == ["final_warning"]


def test_on_time_start_has_full_schedule():
    assert len(clocks.pending_escalations(T0, "standard", T0)) == 3


def test_after_deadline_nothing_pending():
    assert clocks.pending_escalations(T0, "expedited", T0 + timedelta(days=4)) == []


def test_timestamps_round_trip_and_reject_naive():
    assert clocks.fmt_ts(clocks.parse_ts("2026-12-01T15:00:00Z")) == "2026-12-01T15:00:00Z"
    assert clocks.parse_ts("2026-12-01T07:00:00-08:00") == T0
    with pytest.raises(ValueError):
        clocks.parse_ts("2026-12-01T15:00:00")
