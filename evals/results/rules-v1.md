### Drafter `rules-v1` on 24 cases, 72 criterion labels

| Measure | Result |
|---|---|
| Status matches the label (met / not_met / not_found) | 67/72 (93%) |
| Shown to the reviewer correctly as satisfied or not | 70/72 (97%) |
| Cases where every criterion was routed correctly | 22/24 (92%) |
| Shown as satisfied when the label says it is not | 2 |
| Flagged as missing when the label says it is satisfied | 0 |
| Quotes found word for word in the note | 66/66 (100%) |
| Quote covers the labeled evidence | 62/67 (93%) |
| Wrong 'met' calls stopped by the quote check | 2 |
| API cost | $0.0000 (0 in / 0 out tokens) |

Misses:

- L3 `radiographs`: label not_met, drafter not_found
- L8 `conservative_care`: label not_met, drafter met, check flagged earlier_episode
- K7 `kl_grade`: label not_met, drafter met
- C5 `symptoms`: label not_met, drafter met
- C6 `ahi`: label not_met, drafter met, check flagged newer_result_in_note
