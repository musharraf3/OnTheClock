# Evidence checker vs. a drafter that lies

Wrong 'met' findings: 21
Stopped by the checker: 21 (100%)
Slipped through: 0

| First problem found | Count |
|---|---|
| quote_not_in_note | 13 |
| duration_below_minimum | 3 |
| value_below_minimum | 2 |
| planned_not_done | 1 |
| quote_does_not_mention_criterion | 1 |
| earlier_episode | 1 |

Slipped through (need a human to judge context):

- none

## Against a drafter that only quotes real words

The trimmer never edits a word. It tries every span of every sentence
in the note and keeps the first one the checker accepts as met.

Wrong 'met' findings: 21
Stopped by the checker: 19 (90%)
Slipped through: 2

Before the checker read the words just before a quote in the note, 6
slipped, including "start PT next week for 6 weeks" (cut after "will")
and quotes cut after a "denies". What still slips is context a string
check can't judge:

- K7 kl_grade: "Left knee: Kellgren-Lawrence grade 4"
- C5 symptoms: "Epworth score 4"
