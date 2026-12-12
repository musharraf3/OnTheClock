| | Temporal workflow | Plain asyncio |
|---|---|---|
| Requests | 48 | 48 |
| Process kills while drafting | 3 | 2 |
| Requests lost | 0 | 0 |
| Billed drafting calls | 66 | 79 |
| Extra billed calls beyond one per request | 18 | 31 |
| Simulated spend (USD) | 0.5454 | 0.6528 |
| Duplicate reviewer notices | 0 | 0 |
| Escalations on time | yes | not attempted |

Temporal arm: 39 decided by the simulated reviewer, 9 left undecided and recorded as missed deadlines after halfway, at-risk and final-warning escalations (all four, on schedule). Decisions made without a reviewer: 0. Denial with no reason rejected by the update validator: yes.

