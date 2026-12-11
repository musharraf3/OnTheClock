### Drafter `rules-v1` on 24 cases, 72 criterion labels

| Measure | Result |
|---|---|
| Status matches the label (met / not_met / not_found) | 67/72 (93%) |
| Shown to the reviewer correctly as satisfied or not | 68/72 (94%) |
| Cases where every criterion was routed correctly | 20/24 (83%) |
| Shown as satisfied when the label says it is not | 4 |
| Flagged as missing when the label says it is satisfied | 0 |
| Quotes found word for word in the note | 66/66 (100%) |
| Quote covers the labeled evidence | 62/67 (93%) |
| Wrong 'met' calls stopped by the quote check | 0 |
| API cost | $0.0000 (0 in / 0 out tokens) |

Misses:

- L3 `radiographs`: label not_met, drafter not_found
- L8 `conservative_care`: label not_met, drafter met
- K7 `kl_grade`: label not_met, drafter met
- C5 `symptoms`: label not_met, drafter met
- C6 `ahi`: label not_met, drafter met
