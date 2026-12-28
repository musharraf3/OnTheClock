# OnTheClock

Durable prior-authorization review on [Temporal](https://temporal.io): the
regulatory clock keeps running through crashes, a clinician makes every
decision, and every piece of evidence the model points to is checked word for
word against the note.

> **Personal project.** Built on my own time with synthetic data only. It is
> not affiliated with, endorsed by, or used at my employer, and it is not
> medical, coverage, or compliance guidance. The criteria files are
> illustrative and are not any health plan's policy.

## Why

Since January 1, 2026, CMS-0057-F gives Medicare Advantage and most other
impacted payers 72 hours to decide an expedited prior-authorization request and
7 calendar days for a standard one (items and services, not drugs), requires a
specific reason on every denial, and requires public reporting of how long
decisions take.

An LLM can read a clinical note and draft "this criterion is met, here is the
sentence that shows it" in seconds. The hard part is everything around that
call:

- the clock keeps running when a worker crashes, a deploy rolls, or the model
  is rate limited,
- nobody gets paged twice, and nobody is never paged,
- a request with no decision escalates on schedule and never gets decided by
  a timeout,
- a drafted "met" that the note does not support should not reach the reviewer
  looking like evidence (see Results for what a string check still misses).

OnTheClock is that harness.

## How it works

```
PriorAuthReview workflow (one per request)
  draft_review      model drafts findings + quotes     retried; a finished draft is not rebought
                    (if every retry fails, the reviewer gets the note with no draft)
  check_evidence    quotes verified against the note   deterministic
  notify "assigned"                                    sent at most once
  wait for submit_decision (update, validated)
     timer at 50%  -> notify "halfway"
     timer at 80%  -> notify "at_risk"
     timer at 95%  -> notify "final_warning"
     due           -> notify "missed", record outcome   never auto-decides
  record_outcome
```

- **Durable timers.** The 72-hour and 7-day windows are workflow timers, so
  they survive worker restarts and redeploys. A workflow that starts late
  fires the latest escalation it missed, once.
- **Human decisions only.** `submit_decision` is a Temporal update with a
  validator: a reviewer id is required, a denial needs a specific reason, and
  a second decision is rejected. The workflow has no path that approves or
  denies on its own.
- **Exact evidence.** Every quote must appear in the note word for word
  (after normalizing whitespace, quotes, and dashes) and must not cut a word.
  Each "met" is then checked against the criterion: the quote must mention it,
  must not negate it ("has not done physical therapy"), must not be a plan
  ("will start PT"), and any duration or value next to it must meet the
  minimum. A quote whose sentence places the care in a prior episode fails,
  and so does a result dated before another result for the same label when
  the criterion asks for the most recent test. Findings that fail are shown
  to the reviewer as unverified.
- **Idempotent side effects.** Drafts are cached by request, and notices go
  through an outbox keyed by request and kind, so a retried activity never
  pays twice for a finished draft or pages a reviewer twice.

## Results

All numbers below come from scripts in `evals/` on the 24 hand-labeled
synthetic cases in `evals/cases.jsonl` (72 criterion labels across lumbar MRI,
knee arthroplasty, and CPAP). Each case was written with a specific trap:
negated care, planned care, therapy for an earlier episode, the other knee,
an old sleep study, a value just under the line.

**Evidence checker against a drafter that lies** (`evals/run_checker_eval.py`).
A tamperer marks every criterion met. Where it can, it edits the quote to fit
(dropping a "not" or bumping a number); otherwise it keeps the real quote or
makes one up. Of its 21 wrong "met" findings, 8 quotes are edited, 8 are real
and 5 are made up.

| | |
|---|---|
| Wrong "met" findings | 21 |
| Stopped before reaching the reviewer as evidence | 21 (100%) |
| Slipped through | 0 (therapy for a prior episode slipped before the episode cue) |

A second adversary, the trimmer, never edits a word: it cuts real spans out
of the note and keeps the first one the checker accepts. Of its 21 wrong
"met" findings, 19 (90%) are stopped; the two that slip (the other knee and a
low Epworth score) are listed in `evals/results/checker.md`.

**Offline rule drafter** (`evals/run_drafter_eval.py`), the free baseline the
Claude drafter is measured against.

| | |
|---|---|
| Shown to the reviewer correctly as satisfied or not | 70/72 (97%) |
| Cases where every criterion was routed correctly | 22/24 (92%) |
| Shown as satisfied when the label says it is not | 2 |
| Quotes found word for word in the note | 66/66 (100%) |

Before the checker read two context cues, four wrong calls reached the reviewer as satisfied: prior-episode
therapy, the other knee, a low Epworth score and a sleep study from 2019. Two
are now caught in place: a quote whose sentence says the care was for a prior
episode, and an AHI from a test dated before another AHI in the note (the CPAP
criterion asks for the most recent test). Neither cue flagged any finding the
labels call satisfied. Both cues were written after these two cases showed the
gap, so the 24 cases are no longer an unseen test for them. The other knee and a low score are still context a string
check can't judge. That is exactly why a clinician decides.

**Chaos eval** (`evals/chaos_eval.py`). The same 48 requests run through the
Temporal workflow and through a plain asyncio pipeline with retries, against a
simulated model with latency, 15% rate limits, and a bill for every admitted
call. Each arm is killed three times while drafting, aimed at approximate
milestones: when about a quarter, half and three quarters of the requests
(12, 24 and 36 of 48) have a finished draft. A kill lands a little after its
target while in-flight drafts finish, so the report checks every observed kill
point against a declared tolerance of 3 drafts and only calls the billed-call
counts roughly comparable when both arms stay within it. CI runs it and writes
the table to `evals/results/chaos.md`. From CI, seed 11:

| | Temporal workflow | Plain asyncio |
|---|---|---|
| Kills while drafting | 3 | 3 |
| Target milestones (requests drafted) | 12, 24, 36 | 12, 24, 36 |
| Requests drafted when each kill landed | 12, 24, 36 | 13, 25, 37 |
| Requests lost | 0 | 0 |
| Billed drafting calls for 48 requests | 72 | 88 |
| Duplicate reviewer notices | 0 | 0 |
| Escalations on time | yes | not attempted |

The asyncio pipeline is deliberately simple: it has no answer cache, notice
outbox or timer store. A careful team can add all three. The comparison shows
how much of that the workflow engine provides, not that asyncio can't do it.

This is one seed, and timing moves the counts: across CI runs from Dec 12 to
Dec 28, 2026 the Temporal arm billed 68 to 72 calls and the asyncio arm 88 to
90. In one of those runs a kill missed the tolerance, so its report called the
counts not comparable. The zero lost requests, zero duplicate notices and
on-time escalations are what this simulation observed, not guarantees.

In the Temporal arm, 39 requests were decided by the simulated reviewer and
9 were left undecided on purpose. All 9 got all four escalations on schedule
and ended as missed deadlines. None was decided without a reviewer, and a
denial with no reason was rejected.

What durable execution does and doesn't buy, stated plainly: a call that was
in flight when the worker died is paid for in both arms. The workflow is
built to save the work that finished (no redrafting completed requests), keep
the timers, fire each escalation on schedule, send each notice once, and never
let a missed deadline turn into an automatic decision. In this simulation it
did all of those; the run shows that, it doesn't prove it for every failure.

## What has run, and where

| Check | Where it runs | What it needs |
|---|---|---|
| Unit tests, including activity retry tests (`tests/test_activities.py`) | anywhere | nothing |
| Workflow tests (timers, escalations, decision update, replay) | CI, on Temporal's time-skipping test server | the test server download |
| Drafter and checker evals | anywhere, and in CI | nothing |
| Chaos eval | CI, seed 11 | the test server download |
| Claude drafter eval | not run; no results are recorded in `evals/results/` | an API key and `ONTHECLOCK_LIVE=1` |

The activity retry tests call the activities directly against a real SQLite
ledger. They show that a finished draft is never bought again, including by
a new worker reading the same ledger, that a call killed mid-flight is
counted as lost and paid for once more on retry, that a rate-limited call is
not billed, and that a notice retried four times is sent once. None of the
numbers in this README comes from a Temporal dev server or a production
cluster.

## Run it

```bash
pip install -e '.[dev]'
pytest -q                               # unit + Temporal workflow tests
python scripts/demo.py L6               # one reviewer packet, offline
python evals/run_drafter_eval.py        # rule drafter, free
python evals/run_checker_eval.py        # checker vs. tamperer, free
python evals/chaos_eval.py              # crash test, needs Temporal's test server
```

The workflow tests use Temporal's time-skipping test server, which is
downloaded on first use. If it can't start, those tests skip; set
`ONTHECLOCK_REQUIRE_TEMPORAL=1` to make them fail instead (CI does).

To run against a real Temporal server:

```bash
temporal server start-dev
python -m ontheclock.worker --address localhost:7233
```

This starts a worker only. No script here submits requests to it yet; the
tests and the chaos eval show how to start a workflow.

### Drafting with Claude (paid, opt-in)

The default drafter is the offline rule drafter. The Claude drafter uses
`claude-opus-5-5` with structured output and only runs when you opt in:

```bash
pip install -e '.[live]'
export ANTHROPIC_API_KEY=...
ONTHECLOCK_LIVE=1 python evals/run_drafter_eval.py --live
ONTHECLOCK_LIVE=1 python -m ontheclock.worker --live
```

Without `ONTHECLOCK_LIVE=1` the live drafter refuses to start, and the
workflow treats that as non-retryable. Only send synthetic notes.

## Layout

```
src/ontheclock/
  workflows.py     PriorAuthReview: timers, escalations, decision update
  activities.py    draft, check, notify (outbox), record
  quotes.py        exact-quote verification and per-criterion checks
  text.py          normalization, negation, durations, values
  clocks.py        72h / 7d windows and escalation schedule
  extractor.py     rule drafter and opt-in Claude drafter
  simllm.py        simulated model for the chaos eval
  ledger.py        SQLite: billed calls, draft cache, notice outbox
  naive.py         the asyncio baseline
criteria/          illustrative criteria (not any plan's policy)
evals/             cases, drafter, checker and chaos evals, results
tests/             unit, activity retry and Temporal workflow tests
```

## Limits

- 24 cases is enough to catch regressions and show the failure modes, not to
  estimate accuracy on real notes.
- Criteria are simplified and illustrative.
- The chaos eval's spend figures come from the simulated model's token
  estimates at list price, not from real API calls.
- Notices go to a local outbox table, not to a pager or email.
- No live model calls are part of these checks. The Claude drafter has never
  been evaluated here; only the offline rule drafter's numbers are reported.
- The evidence check, notices and outcome record retry without limit. While one
  keeps failing, later escalations and the missed-deadline record wait for it.
- Drafting runs before the first timer starts, so a slow model can delay a
  notice on a request that arrives close to its deadline.

## Status

This is a stopping point, not a product. Everything in **Run it** works
offline except the workflow tests and chaos eval (Temporal test server) and
the opt-in Claude drafter (API key, paid). This is a personal project.

## License

MIT
