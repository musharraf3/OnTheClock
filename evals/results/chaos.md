| | Temporal workflow | Plain asyncio |
|---|---|---|
| Requests | 48 | 48 |
| Kills while drafting | 3 | 3 |
| Requests drafted when each kill landed | 12, 24, 37 | 14, 24, 36 |
| Requests lost | 0 | 0 |
| Billed drafting calls | 69 | 90 |
| Extra billed calls beyond one per request | 21 | 42 |
| Simulated spend (USD) | 0.5702 | 0.7435 |
| Duplicate reviewer notices | 0 | 0 |
| Escalations on time | yes | not attempted |

Both arms were killed 3 times at matched points of progress, so the billed-call counts compare like for like.

Temporal arm: 39 decided by the simulated reviewer, 9 left undecided and recorded as missed deadlines after halfway, at-risk and final-warning escalations (all four, on schedule). Decisions made without a reviewer: 0. Denial with no reason rejected by the update validator: yes.

