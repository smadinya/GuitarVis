---
name: eval-harness
description: Use when running GuitarSet evaluation, interpreting note F1 or string accuracy, comparing runs, or considering adding quality checks to CI. Contains the rule that evaluation must never gate the build.
---

# Evaluation harness

Infrastructure, not a nice-to-have. Without it, "swap in a better model later"
is a wish; with it, it is a measurement.

```bash
make eval-data                    # once: GuitarSet annotations into ~/.cache
make eval                         # oracle mode, test split (player 05)
make eval ARGS="--split dev"      # players 00–04: tune MapperCosts here
uv sync --extra eval-full && make eval-data ARGS=--audio
make eval ARGS=--full             # transcription + structure + mapper
make sweep ARGS="--cost gap_weight=0,0.3"   # dev only: one table row per value
make sweep ARGS="--full --transcription onset_threshold=0.4,0.5"
```

**Oracle mode** feeds ground-truth pitches to the mapper, so its string
accuracy measures stage 4 alone, next to a lowest-fret baseline. **Full mode**
runs the real transcriber and analyzer on the mic audio and reports note F1,
string accuracy over matched notes, and chord accuracy. Tune on `dev`; commit
`test`.

Writes to `eval/results/`, which is **tracked in git** — the whole value is in
comparing runs over time. It looks generated. It is not disposable, and it must
never be added to `.gitignore`.

**The sweep** is how to tune. It always runs on `dev`, tries every combination
of the `--cost` and `--transcription` values it is given (defaults first), and
prints a table. It writes no results file, so `eval/results/` holds only runs a
person chose to make. In full mode it caches each setting's transcriptions in
`~/.cache/guitarvis/sweep`, keyed by the settings, the worker's `CACHE_VERSION`
and the transcriber's constants. A transcriber change that moves none of those
still needs that directory deleted. Like `make eval`, it is unreachable from
`make check`.

## The rule

**Evaluation is measured, never gated.**

`make eval` is unreachable from `make check`, which is the only thing CI runs.
Do not wire it in. Do not add a threshold job. Do not have a workflow read
`eval/results/`.

`apps/eval/tests/test_eval_never_gates_ci.py` enforces one narrow piece of
this mechanically: it fails if any test file under `apps/eval/tests/` — which
`make check` does collect, via `testpaths` in `pyproject.toml` — contains the
literal path `eval/results`. It catches a test written to read that directory
and assert on a metric; it does not catch a threshold added anywhere else
(a workflow file, a script, a test in another package), so it is a tripwire
for the most likely mistake, not a complete guarantee.

A suite that fails because a model got two percent worse on a Tuesday is a
suite people learn to ignore — and then a real failure goes unnoticed.
Correctness is tested and gates the build; quality is measured and does not.
Confusing the two is how a CI suite becomes noise.

If you are about to add a quality check to CI, that is a decision requiring a
new ADR superseding
[`docs/decisions/0004-evaluation-is-measured-not-gated.md`](../../../docs/decisions/0004-evaluation-is-measured-not-gated.md),
not an implementation detail.

## The metrics

| Metric | Meaning |
|---|---|
| **note F1** | An onset within 50ms with the correct pitch counts as a hit |
| **string accuracy** | Of correctly-pitched notes, the share on the right string |
| **chord accuracy** | Frame-wise agreement with the ground-truth chord |
| **overlaps** | Placed notes that start on a string whose previous note still sounds, per 1000 placed. The truth scores zero, so any overlap is the mapper's |
| **held string accuracy** | String accuracy after one shape is held per strummed chord. Plain string accuracy still scores the mapper's own notes |
| **voicing switches** | Pitches repeated by neighbouring onset groups (three or more notes each, one performed chord) that change string, before → after holding |
| **drawn-pitch F1** | A strum's pitches against the true notes around it: its own notes → the shape drawn for it |
| **chord changes caught** | Of neighbouring strums in a passage whose performed chords differ, the share where the second starts a new shape |
| **time marked strummed** | Strummed passages as a share of the excerpts' time |

Ground truth is GuitarSet: audio with string and fret annotations, roughly
three hours of clean solo guitar. Held-out set only.

## Reading the numbers honestly

GuitarSet is clean solo guitar. Real material is dense, distorted, and mixed.
Expect production accuracy meaningfully below what the harness reports, and
treat the number as a relative signal between runs rather than a promise to
users. The design spec's 70–85% figure is for clean recordings.

**String accuracy is the one that isolates stage 4.** Note F1 can fall while
string accuracy holds, which means transcription regressed and the
deterministic mapper is fine. The reverse means the mapper's cost weights
changed for the worse.

## Before a model swap

Run the harness on the current model first and commit the result. A swap
without a before-number is not a measurement, and the whole reason the pipeline
is staged is to make that comparison possible.
