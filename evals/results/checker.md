# Evidence checker vs. a drafter that lies

Wrong 'met' findings: 21
Stopped by the checker: 20 (95%)
Slipped through: 1

| First problem found | Count |
|---|---|
| quote_not_in_note | 13 |
| duration_below_minimum | 3 |
| value_below_minimum | 2 |
| planned_not_done | 1 |
| quote_does_not_mention_criterion | 1 |

Slipped through (need a human to judge context):

- L8 conservative_care: "6 weeks of physical therapy last year for a prior episode"

## Against a drafter that only quotes real words

The trimmer never edits a word. It tries every span of every sentence
in the note and keeps the first one the checker accepts as met.

Wrong 'met' findings: 21
Stopped by the checker: 17 (81%)
Slipped through: 4

Before the checker read the words just before a quote in the note, 6
slipped, including "start PT next week for 6 weeks" (cut after "will")
and quotes cut after a "denies". What still slips is context a string
check can't judge:

- L8 conservative_care: "Completed 6 weeks of physical therapy last year for a prior episode"
- K7 kl_grade: "Left knee: Kellgren-Lawrence grade 4"
- C5 symptoms: "Epworth score 4"
- C6 ahi: "Sleep study in 2019 showed AHI 25"
