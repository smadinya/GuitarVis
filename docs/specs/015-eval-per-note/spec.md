# Per-note Evaluation — Design

**Date:** 2026-12-21
**Status:** Draft for review
**Issue:** [#64](https://github.com/smadinya/GuitarVis/issues/64)
**Research:** [001](../../research/001-evaluation-accuracy.md),
[002](../../research/002-evaluation-next-steps.md)
**Builds on:** [001-guitarvis-design](../001-guitarvis-design/spec.md),
[ADR 0004](../../decisions/0004-evaluation-is-measured-not-gated.md)
**Related issues:** #56 (placement diagnostics and an end-to-end mode), #40
(a real-song test set), #29 (Demucs is not deterministic)

## Purpose

The harness answers "how good is the run" with a handful of rates. It cannot
answer the question this spec exists for: **for each note, was it heard, and
was it placed where a player would put it?** It matches notes, counts, and
discards the pairs. Nobody can list the notes that failed, say why, or say how
sure a number is.

This spec makes the note the unit of measurement. It keeps what the harness
already matches, classifies every truth note and every extra estimate, scores
"heard and placed right" as one number, and reports every headline with an
interval.

### Goals

- A **per-note record** for every truth note and every unmatched estimate, in
  full and in oracle mode.
- **Strict tab F1**: a note counts only if onset, pitch and string are right.
- **Placement given hearing**, on one denominator in both modes, so the gap
  between oracle and full is the cost of imperfect hearing on placement.
- An **error class** for every note (correct, wrong string, timing, octave,
  other pitch, missed, extra).
- **Offset-aware note F1** next to the existing onset-only one.
- **95% intervals** by resampling excerpts, and a paired comparison of two
  runs.
- **Calibration of the placement confidence**, measured only.
- Old results files stay comparable.

### Not goals

- Any change to the pipeline, the mapper, `MapperCosts`, `CACHE_VERSION`, or
  the tab document. Measurement only.
- The diagnostics #56 lists (candidate positions, string confusion matrix,
  voicing accuracy, consistency) and its end-to-end mode. They read the
  per-note record this spec creates; see *Relation to #56*.
- A real-song test set (#40), new datasets, a synthetic degradation set, a
  viewer in the web client. Each is a later spec (see
  [002](../../research/002-evaluation-next-steps.md)).
- A threshold of any kind. Measured, never gated.

### What would make it a failure

A new headline number that cannot be trusted. A metric that quietly changes
meaning, so that the 18 results files in `eval/results/` stop being
comparable. A per-note log that bloats the repository.

## What strict tab F1 is, and is not

Placed notes carry string and fret, and invariant 1 ties them to the pitch:
`pitch_of(string, fret, tuning) == note.midi`. Under a given tuning, a note
that has the right pitch and the right string therefore has the right fret.
**So strict tab F1 equals "note matched and string equal"**, and there is no
separate fret score to add. A fret metric earns its place only if the truth
can differ from standard tuning at the same string and pitch (a capo, an
alternate tuning).

The [GuitarSet paper](https://archives.ismir.net/ismir2018/paper/000188.pdf) (§5.2.1) derives its own fret labels the same way, "since the tuning of the guitar is known", and says nothing about a capo. Whether GuitarSet's excerpts ever differ from standard tuning is not established. Task 1 of the plan
reads the annotations and records the answer here before anything is built on
it. If some excerpts use a capo, their truth fret is not `midi − open string`
and the harness must either read the fret from the file or leave those
excerpts out of placement scoring and say so. It must not derive a fret it
has not checked.

Strict tab F1 still earns its place. It is the one number that says "the note
the user sees is the note that was played", and it falls when either hearing
or placement does.

## Approach

### The per-note record

For each excerpt, after matching, one record per truth note and one per
unmatched estimate:

| Field | Meaning |
|---|---|
| `excerpt` | excerpt name |
| `truth` | onset, duration, midi, string — or none, for an extra |
| `estimate` | onset, duration, midi, string, confidence — or none, for a miss |
| `cls` | the error class below |
| `onset_error` | estimate − truth, seconds, when paired |
| `offset_error` | likewise, when paired |

Matching stays `mir_eval`'s, with the same ±50 ms and exact pitch, so note F1
does not move.

### Error classes

Assigned in this order, each note to the first class that fits:

1. **correct** — matched on onset and pitch, string right.
2. **wrong_string** — matched, string wrong.
3. **timing** — same pitch, onset off by more than 50 ms and at most 250 ms,
   and no better partner. (Needed because `match_notes` stops at 50 ms.)
4. **octave** — onset matched, pitch off by 12, 7 or 19 semitones.
5. **pitch** — onset matched, any other pitch.
6. **missed** — a truth note with no estimate within reach.
7. **extra** — an estimate with no truth.

Classes 3–5 look for partners among truth notes that matching left over, so
they split what would otherwise all be "missed" and "extra". They do not
change the matched set, so note F1 is untouched.

*Equivalent fingering* (same pitch, a different playable position) is
deliberately not a class. The mapper already contains a playability cost, and
scoring against it would flatter it. A later spec can define equivalence by
hand span and string set, independent of `MapperCosts`.

### The metrics

| Metric | Numerator | Denominator |
|---|---|---|
| Note F1 (onset) | matched | unchanged |
| Note F1 (onset and offset) | matched with offset within max(50 ms, 20% of the truth duration) | truth + estimated |
| **Strict tab F1** | matched, string right | truth + estimated |
| **Placement given hearing** | matched, string right | matched |
| Oracle placement | the same definition, with perfect pitches in | truth |

Here "estimated" is the notes the **mapper placed**, which is what a user
sees; note F1 (onset) stays on the transcriber's output, as today, so it does
not move. The offset-aware figure filters the onset-matched pairs by offset.
It is not `mir_eval`'s own offset-aware matching, which may pair differently,
so it can differ slightly from a published number.

Placement given hearing is today's full-mode `string` figure. Strict tab F1
and the oracle row are new. **`string` in the results files keeps its current
definition**, so old and new files compare; the new numbers sit beside it
under new keys.

In oracle mode the matched set is every truth note the mapper kept, so
placement given hearing and strict tab F1 reduce to oracle string accuracy
on kept notes. The report states both denominators, so a reader can see the
two modes agree where they should.

### Intervals

Per-excerpt scores are kept, and the report adds a 95% percentile interval
from 2,000 resamples of **excerpts**, for strict tab F1, note F1 and placement
given hearing. Notes within an excerpt are correlated, so resampling notes
would give intervals that are too narrow.

Two limits, stated in the report:

- The test split is one player (05), so the interval covers excerpt variation,
  not player variation.
- Resampling is seeded, so a run's numbers are reproducible.

A second command compares two results files: it resamples the same excerpts in
both and reports the paired difference with its interval. It needs both files
to carry per-excerpt counts; older ones lack the new counts and are refused
with a message, not read as zero.

### Calibration

For note confidence and placement confidence, the report gives a table by
confidence band (count, rate of being right), plus ECE with ten equal-width
bands and the Brier score. **It measures; it does not change the mapper.**
The placement confidence is today the transcriber's confidence copied over
(`stages/fretboard.py`), so its table will most likely show that confidence
carries little about whether the string is right. Whether to give the mapper
its own confidence is a decision for a later spec, taken with this table in
hand.

### Where the per-note log lives

`eval/results/` is tracked and is the history. A per-note record is about nine
thousand rows a run; committed, every results file would grow by hundreds of
kilobytes, and diffs would be noise.

| Option | Verdict |
|---|---|
| Rows inside the results JSON | Rejected: repository growth, unreadable diffs |
| Beside the results, gitignored | Rejected: `eval/results/` must never be gitignored, and a second ignored folder next to it invites mistakes |
| **`~/.cache/guitarvis/eval-notes/<result file name>.jsonl.gz`, summary in git** | **Chosen.** The commit and dataset reproduce it. |
| Commit a compressed log for chosen baselines | Allowed later by hand; no convention yet |

The results JSON records the log's file name, so a reader knows what to
regenerate. A run that cannot write the cache directory warns and carries on.

### Versioning, so history stays honest

Results files gain `metrics_version`, starting at 2. Files without it are
version 1. The comparison command refuses to compare across versions for the
new metrics; for the old keys (`string`, `note`) it compares as before.
A missing field means "not measured", never zero.

### Relation to #56

| #56 asks for | Here |
|---|---|
| Accuracy by number of candidate positions | Reads the record; its own spec |
| String confusion matrix, error by string distance | Reads the record; its own spec |
| Voicing accuracy, repeated-pitch consistency | Reads the record; its own spec |
| An end-to-end mode scoring the stored document | Its own spec; needs #29 |
| Strings pinned in `test_end_to_end.py` | Its own spec; this one is a gating test |

This spec does the foundation: those diagnostics need the matched pairs, and
today the pairs do not survive. Doing it first means each of #56's items is a
small reader of the record, not a second change to the runner.

## Alternatives considered

- **Hand-found tabs as ground truth.** Rejected as a headline: one pitch set
  has many valid fingerings, tabs have no timing, and scraping carries
  copyright risk ([001](../../research/001-evaluation-accuracy.md#should-we-hand-find-tabs-and-compare)).
- **Replace the existing metrics.** Rejected. Redefining `string` would make
  the 18 results files in `eval/results/` incomparable.
- **Per-note rows in the results JSON.** Rejected, above.
- **Cost-weighted partial credit for fingerings.** Rejected for now: it bakes
  a playability model into the metric, which the mapper shares.

## Consequences

- Strict tab F1 will be lower than note F1 and placement given hearing
  separately. That is the point; it should be read as the first honest
  "heard and placed" number, not as a regression.
- The comparison command makes small differences visible as noise, or not.
  The existing 0.2-point differences between runs may turn out to be inside the
  interval.
- A cache directory the harness now writes to. It is disposable.

## Risks

- **Capo or alternate tuning in GuitarSet.** Checked first (Task 1).
- **Taxonomy rules that misclassify.** Mitigated by tests on hand-built notes
  with known classes (shifted onsets, octave shifts, swapped strings).
- **Intervals read as more than they are.** One player; the report says it.
- **`ExcerptScore` grows.** It is a frozen dataclass built in two places in
  `runner.py`; the new fields are optional with a default, as the existing
  ones are.
- **Cache keyed wrongly.** The log name is the results file's name, which
  carries commit, mode and split, and `-dirty` for a dirty tree.

## Out of scope, later specs

A second dataset (GOAT, Guitar-TECHS); a synthetic degradation set; a
recorded real-song set; a mapper confidence; a viewer. See
[002](../../research/002-evaluation-next-steps.md).

## Done when

- `make eval` (oracle and full) writes strict tab F1, placement given
  hearing, offset-aware F1, class counts, intervals and calibration under a
  `metrics_version` of 2, and a clean `test` results file for each mode is
  committed as the before-number.
- The per-note log for those runs is written to the cache and named in the
  results.
- The compare command reports a paired difference between the last two
  committed runs.
- The metric tests pass in `make check`, and nothing in `make check` reads
  `eval/results`.
- This spec records what Task 1 found about capo and tuning.
