"""Print the packet a reviewer would see for one synthetic request. Offline, free.

python scripts/demo.py L6
"""

from __future__ import annotations

import sys

from ontheclock.clocks import due_at, escalation_schedule, fmt_ts, parse_ts
from ontheclock.criteria import load
from ontheclock.evaluation import load_cases, request_from_case
from ontheclock.extractor import RuleDrafter
from ontheclock.quotes import check_draft


def main() -> None:
    case_id = sys.argv[1] if len(sys.argv) > 1 else "L6"
    case = next(c for c in load_cases() if c["case_id"] == case_id)
    req = request_from_case(case)
    crit_set = load(req.service)
    draft = RuleDrafter().draft(req, crit_set)
    checked = check_draft(req.note, draft, list(crit_set.criteria))
    received = parse_ts(req.received_at)

    print(f"Request {req.request_id}: {req.service} ({req.urgency})")
    print(f"Received {fmt_ts(received)}, decision due {fmt_ts(due_at(received, req.urgency))}")
    for at, level in escalation_schedule(received, req.urgency):
        print(f"  escalates to '{level}' at {fmt_ts(at)} if nobody has decided")
    print()
    print(req.note)
    print()
    for cf in checked.findings:
        f = cf.finding
        flag = "ok" if cf.ok else "CHECK: " + ", ".join(cf.problems)
        print(f"- {f.criterion_id}: {f.status} [{flag}]")
        if f.quote:
            print(f'    "{f.quote}"')
    print()
    if checked.documentation_complete:
        print("Documentation looks complete. A clinician still decides.")
    else:
        print("Documentation incomplete or unverified for: " + ", ".join(checked.missing))
        print("A clinician decides. The system never approves or denies on its own.")


if __name__ == "__main__":
    main()
