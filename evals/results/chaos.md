| | Temporal workflow | Plain asyncio |
|---|---|---|
| Requests | 48 | 48 |
| Kills while drafting | 3 | 3 |
| Target milestones (requests drafted) | 12, 24, 36 | 12, 24, 36 |
| Requests drafted when each kill landed | 12, 24, 36 | 13, 25, 37 |
| Requests lost | 0 | 0 |
| Billed drafting calls | 72 | 88 |
| Extra billed calls beyond one per request | 24 | 40 |
| Simulated spend (USD) | 0.5949 | 0.7271 |
| Duplicate reviewer notices | 0 | 0 |
| Escalations on time | yes | not attempted |

Kills are aimed at approximate milestones and may land up to 3 drafts from their target. Every kill in both arms landed within that tolerance, so the billed-call counts are roughly comparable.

Temporal arm: 39 decided by the simulated reviewer, 9 left undecided and recorded as missed deadlines after halfway, at-risk and final-warning escalations (all four, on schedule). Decisions made without a reviewer: 0. Denial with no reason rejected by the update validator: yes.

Lost requests, duplicate notices and escalation timing are what this one simulated run observed, not guarantees. Spend comes from simulated token estimates at list price.
