"""Decision clocks for prior authorization.

The CMS Interoperability and Prior Authorization final rule (CMS-0057-F)
asks impacted payers, Medicare Advantage organizations included, to send
decisions within 72 hours for expedited requests and within seven calendar
days for standard requests, from January 1, 2026.

This module counts those windows as plain elapsed time from receipt
(72 h and 7 x 24 h). Real counting rules, extensions and state rules are
more detailed. This is a demonstration, not compliance guidance.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

WINDOWS: dict[str, timedelta] = {
    "expedited": timedelta(hours=72),
    "standard": timedelta(days=7),
}

# Fractions of the window at which the workflow escalates if no reviewer
# has decided. The last one leaves a few hours for a supervisor to act.
ESCALATION_POINTS: tuple[tuple[float, str], ...] = (
    (0.50, "halfway"),
    (0.80, "at_risk"),
    (0.95, "final_warning"),
)


def parse_ts(value: str) -> datetime:
    """Parse an ISO-8601 timestamp and return it as an aware UTC datetime."""
    ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        raise ValueError(f"timestamp has no time zone: {value!r}")
    return ts.astimezone(timezone.utc)


def fmt_ts(ts: datetime) -> str:
    if ts.tzinfo is None:
        raise ValueError("naive datetime")
    return ts.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def window(urgency: str) -> timedelta:
    try:
        return WINDOWS[urgency]
    except KeyError as exc:
        raise ValueError(f"unknown urgency {urgency!r}") from exc


def due_at(received_at: datetime, urgency: str) -> datetime:
    return received_at + window(urgency)


def escalation_schedule(received_at: datetime, urgency: str) -> list[tuple[datetime, str]]:
    """Return (when, level) pairs in time order, ending before the deadline."""
    span = window(urgency)
    return [(received_at + span * frac, level) for frac, level in ESCALATION_POINTS]


def pending_escalations(
    received_at: datetime, urgency: str, now: datetime
) -> list[tuple[datetime, str]]:
    """Escalations that are still in the future at ``now``.

    A workflow that starts late (for example a request that sat in an intake
    queue) skips the points already passed and fires the most recent missed
    one at once, so a supervisor still hears about it.
    """
    schedule = escalation_schedule(received_at, urgency)
    future = [(at, lvl) for at, lvl in schedule if at > now]
    passed = [(at, lvl) for at, lvl in schedule if at <= now]
    if passed and now < due_at(received_at, urgency):
        return [(now, passed[-1][1])] + future
    return future
