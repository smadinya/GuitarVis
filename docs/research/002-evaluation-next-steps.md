# Research 002 — Evaluation: concrete next steps

Branch: `015-eval-per-note` (was `research-evaluation`) · Date: 2026-12-21 · Research only, no code changed.
**Verification status:** the dataset rows below were re-read against the dataset
pages and papers, with links; see 001, section 2, for the full table and for
corrections to the first draft.
Builds on [001](001-evaluation-accuracy.md). Findings there are not repeated;
read its sections 1 and 3 first.

## Summary

Three tracks, in this order. Each stands alone, but each makes the next cheaper.

| Track | What changes | Cost | Unlocks |
|---|---|---|---|
| A. Metrics | Keep per-note matches, add fret, strict tab F1, taxonomy, intervals | small–medium | Every later decision is measured per note |
| B. Eval system | Per-note logs outside git, versioned metric definitions, slices, report | medium | Comparable runs over time; usable diagnosis |
| C. Datasets | GuitarSet fully used, then electric/DI, then synthetic, then recorded real songs | small → large | Evidence beyond clean acoustic solo |

Recommendation: do A and the first half of B as one piece of work, in one spec.
It needs no new data and answers the original question on the data we have.
Start C-1 (using GuitarSet's unused channels and players) in parallel because
it is nearly free. Defer everything else until A's first report shows where the
errors are.

Two facts from the 001 audit drive this ordering. Placement, not hearing, is
the weak stage (66.8% string accuracy with perfect pitches). And the harness
discards per-note pairs, so today nobody can say which notes fail or why.

## Track A — Accuracy metrics

### A1. Keep the matched pairs (prerequisite for everything)

`match_notes` already returns pairs; the runner reduces them to counts. Keep
them, plus unmatched truth and unmatched estimates, as a per-note record.

Per-note record, one per truth note or unmatched estimate: excerpt id,
truth onset/offset/pitch/string/fret, estimate onset/offset/pitch/string/fret
(if any), estimate confidence, taxonomy class, signed onset error, signed
offset error.

### A2. Truth fret

`TruthNote` has no fret. Options:

| Option | How | Risk |
|---|---|---|
| Derive: fret = pitch − open-string pitch | one line, standard tuning | wrong under a capo or alternate tuning; the [GuitarSet paper](https://archives.ismir.net/ismir2018/paper/000188.pdf) (§5.2.1) says its own fret labels are derived this way from pitch and an assumed known tuning, and mentions no capo; **whether the JAMS files record either is still unchecked** |
| Read from the annotation | if the source carries fret directly | unverified that it does |

First task, 30 minutes: inspect a handful of GuitarSet JAMS files for tuning,
capo and fret fields, and write the answer into the spec. Do not assume.

### A3. Metric set, with a recommended default

| Metric | Denominator | Role |
|---|---|---|
| Note F1 onset | all truth/estimates | keep, unchanged, so history stays comparable |
| Note F1 onset+offset | same | new; shows duration/segmentation problems |
| **Strict tab F1** | all truth/estimates | new headline; one number for "heard and placed right" |
| Placement accuracy given pitch match (TDR) | pitch-matched notes | new; isolates stage 4 under real transcription |
| Oracle placement accuracy | all truth notes | keep; **same definition as the line above but with perfect pitches** |
| Error taxonomy rates | all truth + extra notes | new; per class |
| Calibration (note, placement) | per note | new |

The key move is giving full and oracle modes one placement definition. Then
`oracle − full` is the cost of imperfect hearing on placement, a number nobody
has today. The 58.8% vs 66.8% gap cannot be read that way now because the
denominators differ.

Options for ambiguity (several fingerings, same pitch):

1. **Strict only.** Simple, honest, but penalises valid alternatives.
2. **Strict plus equivalent-fingering** (same pitch, valid alternative
   position, within a hand box). Report both, label the second experimental.
   Recommended: it separates "wrong" from "different but playable".
3. **Cost-weighted partial credit.** Fingering-cost distance as the penalty.
   More informative, but it bakes a playability model into the metric, so the
   metric and the mapper could share a bias. Not recommended yet.

Note on option 2 and the mapper: the mapper already contains a playability
cost. Scoring "equivalent" with that same cost would flatter it. Define
equivalence by hand span and string set, independent of `MapperCosts`.

### A4. Statistics

- Per-track scores, then mean/median/IQR.
- 95% intervals from resampling tracks. Paired bootstrap for run-to-run
  comparison.
- Today's test split is one player and 60 excerpts. Resampling tracks within
  one player gives a narrow interval that does **not** cover player-to-player
  variation. Say so in the report, and prefer option C-1 below.

### A5. Calibration

The client's `HIDE` and `FULL` thresholds were measured against note
precision. Placement confidence is a copy of transcriber confidence, so it
carries no information about whether the string is right. Two options:

1. Measure only: reliability diagram and ECE for placement, report that it is
   uncalibrated. Zero risk.
2. Then, as a separate spec, give the mapper its own placement confidence
   (e.g. cost margin between best and second-best path). That is a pipeline
   change, touches `CACHE_VERSION` and possibly the tab document, and is out
   of scope for evaluation work. Option 1 tells us whether it is worth it.

## Track B — The evaluation system as a whole

### B1. Where per-note data lives (the constraint that shapes the design)

`eval/results/` is tracked in git and its value is run-to-run comparison.
A per-note log is roughly one record per note: ~9,000 per run, times many
runs. Putting it in git will bloat the repo.

| Option | Pros | Cons |
|---|---|---|
| Per-note log in the tracked results JSON | one artefact | repo growth; noisy diffs |
| Per-note log in `~/.cache/guitarvis/` (like the sweep cache), summary in git | repo stays small | log not reproducible from git alone; must re-run to inspect an old run |
| Per-note log gitignored next to results, keyed by the result file's name | easy to find | `eval/results` must never be gitignored, so use a *different* directory |
| Compressed log committed only for chosen "baseline" runs | history for runs that matter | needs a convention |

Recommended: cache plus tracked summary by default, committed compressed
logs only for named baselines. A run is reproducible from its commit hash and
dataset, so the log can be regenerated.

### B2. Versioning metric definitions

Changing a metric (A3) makes new results incomparable to the 18 existing
files. Options:

1. Add a `metrics_version` field; refuse to compare across versions silently.
2. Re-run the oracle and full modes at the commits of the two or three
   baselines that matter, with the new code, and commit those.

Do both. Re-running old commits needs the dataset and, for full mode, the
audio (~650 MB); check this machine has them before promising it.

### B3. Reports

Today: a JSON file and a console summary. Needed to actually *use* the new
data, in order of value:

1. A text/Markdown run report: headline metrics with intervals, taxonomy
   table, calibration table, slices.
2. A run-to-run diff report (paired, with intervals).
3. A "worst notes / worst excerpts" listing, so a person can listen to the
   failures.
4. Only later, a viewer in the web client. Not needed to answer the question.

### B4. Slices

Cheap and informative: player, style, string, fret region, polyphony, pitch
range, tempo and key (the `name` field already holds tempo, key and
progression and is unparsed). Slicing is where "which parts to improve" gets
answered; the headline number will not show it.

### B5. Guardrails (ADR 0004)

All of the above stays out of `make check`. In particular:
`apps/eval/tests/test_eval_never_gates_ci.py` fails if any test under
`apps/eval/tests/` contains the literal `eval/results`, so new report tests
must take paths as arguments and use temp dirs. Unit tests for the metric
code itself (taxonomy on a hand-built set of notes; strict F1 on known cases)
are fine and valuable. They test correctness, not quality.

### B6. Evaluating the evaluator

Before trusting a new metric, test it on synthetic cases with known answers:
perfect output scores 1.0; shifting every onset by 80 ms drops onset F1 to 0
and the taxonomy reports "timing"; moving every note up an octave reports
"octave"; swapping strings but not pitches leaves pitch F1 intact and drops
strict F1. This is the cheapest guard against a wrong headline number.

## Track C — Datasets

### C-1. Use more of GuitarSet (nearly free)

Today: player 05 only for test, the mono mic channel only.

- **More players in the measured set.** Options: keep dev/test as is for
  tuning discipline, and add a *report-only* leave-one-player-out run
  (six folds) so intervals reflect player variance. The mapper has few tuned
  parameters, so leakage risk is small, but the sweep's dev/test discipline
  must not be loosened silently. Needs a decision.
- **Other channels.** GuitarSet provides other audio views; the audit says
  only the mono mic is used. Running the mix or pickup channel is a
  robustness check. Verify which are available in the `--audio` download.

### C-2. A second public dataset (electric / DI)

| Candidate | Fit | Blocker |
|---|---|---|
| [GOAT](https://arxiv.org/abs/2509.22655) | real DI electric with tab, techniques, alternate tunings | [Zenodo record](https://zenodo.org/records/15690894) is **CC BY-NC 4.0** (non-commercial), files by request form |
| [Guitar-TECHS](https://arxiv.org/abs/2501.03720) | CC BY 4.0, electric, six per-string MIDI tracks | mostly isolated techniques/scales; **no fret labels**, so fret would be derived from pitch and tuning |
| [GAPS](https://arxiv.org/abs/2408.08653) | 14 h classical; **no dataset licence found** | fret labels come from crowdsourced MusicXML tablature, not measured fretting |

Order: verify labels and licences (a half-day read of the papers and a
download of Guitar-TECHS' metadata), then pick one. Dataset adapters should
produce the same truth shape as `dataset.py`. Keep any dataset we cannot
redistribute out of the repo and out of `make eval-data` defaults.

### C-3. Synthetic degradation set (private)

Render ~50–100 tabs with several renderers, degrade one factor at a time,
transcribe stems and mixes. Value: sensitivity analysis and the
separation-vs-transcription split. Limits: optimistic absolute numbers; tab
source licensing (use tabs we have rights to, or generate from MIDI we
write). Build after A and B, because it is only useful with per-note
reporting.

### C-4. Recorded real songs with true placement

The only route to exact placement on real arrangements. Options by cost:

| Option | Cost | Gives |
|---|---|---|
| Record someone playing a chosen tab (DI or mic), no hardware | hours per song | placement truth by construction, timing needs alignment |
| Same plus a per-string MIDI pickup | pickup purchase plus setup | measured string, per-note timing |
| Correct the model's own output by ear | fastest | cheap but anchored to model errors |

Start with 10 songs of ~30 s, double-annotating part, measure the real
per-song spread, and only then size the full set (001 section 4).

### C-5. Hand-found tabs

Keep as an optional local check only. Reasons are in 001.

## Decisions needed

1. Do we accept leave-one-player-out as a report-only addition, keeping the
   `dev`/`test` split for tuning?
2. Per-note logs: cache plus tracked summary (recommended), or committed
   baselines?
3. Strict-only or strict-plus-equivalent for the placement headline?
4. Is a second dataset worth a licence review now, or after the first report?
5. Who records real songs, and on what instrument?

## Risks

- Redefining metrics breaks history unless versioned and re-run (B2).
- Better measurement may lower the headline numbers. That is the point, but
  say so beforehand to avoid it reading as a regression.
- GuitarSet capo/tuning handling is unchecked (A2); a wrong derived fret would
  silently poison strict tab F1.
- Per-note records and slices make small groups; with one test player,
  per-slice numbers will be noisy. Report counts next to every slice.

## Suggested first spec

`015-eval-per-note` (number is the next free one after 014; confirm with
`ls docs/specs`). Scope: A1–A4, B1–B2, B4 (without tempo/key parsing),
B5–B6, report B3.1. Out of scope: calibration changes to the mapper,
new datasets, viewer.
