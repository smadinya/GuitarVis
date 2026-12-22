# Per-note Evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the note the unit of evaluation: a per-note record, an error
class per note, strict tab F1, offset-aware F1, intervals, and placement
calibration, with old results files still comparable.

**Architecture:** Two new pure modules in `apps/eval` (`notes.py` for records
and classes, `stats.py` for intervals and calibration) and one comparison
module. `runner.py` keeps the pairs it already computes and hands them to
them. `results.py` records a `metrics_version` and the per-note log's name.
Nothing under `apps/worker`, `packages/` or `web/` changes.

**Tech Stack:** Python 3.12, standard library for the new modules, pytest.
`mir_eval` stays where it is (the `eval-full` extra, imported lazily).

**Spec:** [spec.md](spec.md)

## Global Constraints

- **Measured, never gated** (ADR 0004). Nothing here is reachable from a CI
  threshold. No test under `apps/eval/tests/` contains the literal path
  `eval/results` (`test_eval_never_gates_ci.py`); tests take paths as
  arguments and use `tmp_path`.
- No file under `apps/worker`, `apps/api`, `packages/` or `web/` is edited.
  `CACHE_VERSION` and `SCHEMA_VERSION` do not change. `make schema` is not
  needed.
- Existing keys in the results files (`string`, `note`, `chord`, `strumming`,
  `overlaps`, `precision_by_confidence`) keep their meaning. New numbers get
  new keys.
- A missing field means "not measured", never zero.
- `apps/eval` must not import `numpy` or `mir_eval` at module level in a
  module that oracle mode loads. `notes.py` and `stats.py` use the standard
  library only.
- Tune on `dev`, commit `test`. Only clean `test` results are committed.
- Every new function is tested on hand-built notes with a known answer before
  it touches the runner (spec: *Evaluating the evaluator*).
- Estimated notes for strict tab F1 and the per-note record are the notes the
  **mapper placed** (what a user sees). Note F1 (onset) stays on the
  transcriber's output, as today, so it does not move. The spec's
  "estimated" in the strict-tab row means the placed notes.

## File Structure

| File | Change |
|---|---|
| `apps/eval/src/guitarvis_eval/notes.py` | new: `NoteRecord`, `classify`, `oracle_pairs`, `ratio parts` |
| `apps/eval/src/guitarvis_eval/stats.py` | new: `interval`, `paired_interval`, `ece`, `brier` |
| `apps/eval/src/guitarvis_eval/notelog.py` | new: write and read the per-note log in the cache |
| `apps/eval/src/guitarvis_eval/compare.py` | new: `python -m guitarvis_eval.compare A B` |
| `apps/eval/src/guitarvis_eval/runner.py` | modify: keep pairs, add fields, summarize new keys |
| `apps/eval/src/guitarvis_eval/results.py` | modify: `metrics_version`, `note_log` |
| `apps/eval/src/guitarvis_eval/__main__.py` | modify: write the log, print the new table |
| `apps/eval/tests/test_notes.py`, `test_stats.py`, `test_notelog.py`, `test_compare.py` | new |
| `apps/eval/tests/test_full.py`, `test_oracle.py`, `test_results.py` | modify |
| `eval/results/README.md` | modify: document the new metrics and version |
| `Makefile` | modify: `compare` target |
| `docs/specs/015-eval-per-note/spec.md` | modify: record Task 1's finding |
| `eval/results/<date>-<sha>-{oracle,full}-test.json` | new: the before-numbers, from a clean tree |

---

## Task 1: Establish what GuitarSet says about capo and tuning

No code. The spec's strict-tab argument assumes truth fret is implied by
string and pitch. Check it before building on it.

- [ ] **Step 1:** Run `make eval-data` if the annotations are not present.
- [ ] **Step 2:** Read the metadata of every annotation file and list the
  keys. From the repository root:

```bash
python -I - <<'EOF'
import json, pathlib, collections
root = pathlib.Path.home() / ".cache/guitarvis/guitarset/annotation"
keys = collections.Counter()
for p in sorted(root.glob("*.jams")):
    d = json.loads(p.read_text())
    keys.update(d["file_metadata"].keys())
    for a in d["annotations"]:
        keys.update("ann." + k for k in a["annotation_metadata"].keys())
        if a["namespace"] == "note_midi":
            keys.update("sandbox." + k for k in (a.get("sandbox") or {}).keys())
print(keys)
EOF
```

- [ ] **Step 3:** Look at one file's `sandbox` and `file_metadata` by eye for
  anything naming a capo, tuning or fret. Also compare, for every truth note,
  `round(value)` against the open-string pitch for its string, and print the
  minimum of `round(value) − open` across all files: a negative number means
  an excerpt is tuned lower than standard or the string index is not what the
  reader assumes.
- [ ] **Step 4:** Write the answer into `spec.md` under *What strict tab F1
  is, and is not*, replacing the sentence "Whether GuitarSet's excerpts ever
  do is not established" with the finding and the command that produced it.
  If a capo or alternate tuning appears, add a task before Task 2 that either
  reads the fret from the file or excludes those excerpts and reports their
  count.
- [ ] **Step 5:** Commit: `docs(015): what GuitarSet records about capo and tuning`

## Task 2: The per-note record and error classes

**Files:** `apps/eval/src/guitarvis_eval/notes.py`,
`apps/eval/tests/test_notes.py`

- [ ] **Step 1: Write the failing tests.**

```python
"""Per-note records: every truth note and every extra estimate gets one class."""

from guitarvis_core.contracts import TabNote
from guitarvis_eval.dataset import TruthNote
from guitarvis_eval.notes import classify


def truth(onset: float, midi: int, string: int, duration: float = 0.5) -> TruthNote:
    return TruthNote(onset=onset, duration=duration, midi=midi, string=string)


def placed(
    onset: float, midi: int, string: int, duration: float = 0.5, confidence: float = 0.9
) -> TabNote:
    return TabNote(
        onset=onset,
        duration=duration,
        midi=midi,
        string=string,
        fret=midi - (40, 45, 50, 55, 59, 64)[string],
        confidence=confidence,
    )


def classes(
    t: list[TruthNote], e: list[TabNote], pairs: list[tuple[int, int]]
) -> list[str]:
    return sorted(r.cls for r in classify(t, e, pairs))


def test_matched_note_on_the_right_string_is_correct() -> None:
    assert classes([truth(0, 64, 5)], [placed(0.01, 64, 5)], [(0, 0)]) == ["correct"]


def test_matched_note_on_another_string_is_wrong_string() -> None:
    assert classes(
        [truth(0, 64, 5)],
        [
            placed(
                0,
                64,
                4,
            )
        ],
        [(0, 0)],
    ) == ["wrong_string"]


def test_late_onset_beyond_tolerance_is_timing_not_missed_and_extra() -> None:
    assert classes([truth(0, 64, 5)], [placed(0.12, 64, 5)], []) == ["timing"]


def test_onset_beyond_250ms_is_a_miss_and_an_extra() -> None:
    assert classes([truth(0, 64, 5)], [placed(0.4, 64, 5)], []) == ["extra", "missed"]


def test_octave_up_with_matching_onset_is_octave() -> None:
    assert classes([truth(0, 52, 3)], [placed(0, 64, 5)], []) == ["octave"]


def test_other_pitch_with_matching_onset_is_pitch() -> None:
    assert classes([truth(0, 64, 5)], [placed(0, 66, 5)], []) == ["pitch"]


def test_unpaired_truth_is_missed_and_unpaired_estimate_is_extra() -> None:
    assert classes([truth(0, 64, 5)], [placed(2, 60, 4)], []) == ["extra", "missed"]


def test_an_estimate_is_used_once() -> None:
    # One late estimate cannot explain two truth notes.
    t = [truth(0, 64, 5), truth(0.1, 64, 5)]
    result = classes(t, [placed(0.15, 64, 5)], [])
    assert result.count("timing") == 1 and result.count("missed") == 1


def test_every_note_is_counted_exactly_once() -> None:
    t = [truth(0, 64, 5), truth(1, 60, 4), truth(2, 50, 2)]
    e = [placed(0, 64, 5), placed(1.1, 60, 4), placed(5, 40, 0)]
    records = classify(t, e, [(0, 0)])
    assert sum(r.truth is not None for r in records) == len(t)
    assert sum(r.estimate is not None for r in records) == len(e)


def test_onset_and_offset_errors_are_signed_estimate_minus_truth() -> None:
    (record,) = classify([truth(1.0, 64, 5, 0.5)], [placed(1.02, 64, 5, 0.4)], [(0, 0)])
    assert round(record.onset_error, 3) == 0.02
    assert round(record.offset_error, 3) == -0.08
```

- [ ] **Step 2:** `uv run pytest apps/eval/tests/test_notes.py -q`. Expected:
  fails with `ModuleNotFoundError: guitarvis_eval.notes`.
- [ ] **Step 3: Implement.**

```python
"""One record per truth note and per extra estimate, with the reason it failed.

Pairs come from the matching the harness already does (mir_eval in full mode,
exact onset and pitch in oracle mode). This module only reads them: it never
changes which notes matched, so note F1 cannot move because of it.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from guitarvis_core.contracts import TabNote

from guitarvis_eval.dataset import TruthNote

ONSET_TOLERANCE_SEC = 0.05
TIMING_REACH_SEC = 0.25
# Octaves, plus a fifth and an octave-and-a-fifth: the usual harmonic confusions.
OCTAVE_LIKE = frozenset({12, 7, 19})
CLASSES = (
    "correct",
    "wrong_string",
    "timing",
    "octave",
    "pitch",
    "missed",
    "extra",
)


@dataclass(frozen=True)
class NoteRecord:
    cls: str
    truth: int | None  # index into the excerpt's truth notes
    estimate: int | None  # index into the placed notes
    onset_error: float | None = None  # estimate - truth, seconds
    offset_error: float | None = None


def classify(
    truth: Sequence[TruthNote],
    estimated: Sequence[TabNote],
    pairs: Sequence[tuple[int, int]],
) -> list[NoteRecord]:
    records: list[NoteRecord] = []
    for t, e in pairs:
        cls = "correct" if truth[t].string == estimated[e].string else "wrong_string"
        records.append(_paired(cls, t, e, truth, estimated))

    free_t = set(range(len(truth))) - {t for t, _ in pairs}
    free_e = set(range(len(estimated))) - {e for _, e in pairs}

    # Leftovers pair by closest onset, each note used once.
    candidates = sorted(
        (abs(estimated[e].onset - truth[t].onset), t, e)
        for t in free_t
        for e in free_e
        if abs(estimated[e].onset - truth[t].onset) <= TIMING_REACH_SEC
    )
    for gap, t, e in candidates:
        if t not in free_t or e not in free_e:
            continue
        cls = _leftover_class(truth[t], estimated[e], gap)
        if cls is None:
            continue
        free_t.remove(t)
        free_e.remove(e)
        records.append(_paired(cls, t, e, truth, estimated))

    records += [NoteRecord("missed", t, None) for t in sorted(free_t)]
    records += [NoteRecord("extra", None, e) for e in sorted(free_e)]
    return records


def _leftover_class(truth: TruthNote, estimate: TabNote, gap: float) -> str | None:
    if estimate.midi == truth.midi:
        return "timing" if gap > ONSET_TOLERANCE_SEC else None
    if gap > ONSET_TOLERANCE_SEC:
        return None  # a different pitch far from the onset is no explanation
    shift = abs(estimate.midi - truth.midi)
    return "octave" if shift in OCTAVE_LIKE else "pitch"


def _paired(
    cls: str,
    t: int,
    e: int,
    truth: Sequence[TruthNote],
    estimated: Sequence[TabNote],
) -> NoteRecord:
    a, b = truth[t], estimated[e]
    return NoteRecord(
        cls,
        t,
        e,
        onset_error=b.onset - a.onset,
        offset_error=(b.onset + b.duration) - (a.onset + a.duration),
    )
```

  A matched note with the same pitch inside 50 ms never reaches
  `_leftover_class` (it is already in `pairs`); the `None` return covers the
  case where mir_eval left a note unmatched that is within tolerance, which
  stays "missed" and "extra" rather than being invented as a match.

- [ ] **Step 4:** Run the tests. Expected: all pass. If
  `test_an_estimate_is_used_once` fails, the greedy loop is reusing a note.
- [ ] **Step 5:** `make check`, then commit:
  `feat(015): per-note records and error classes`

## Task 3: Ratio parts, offset-aware match, and oracle pairs

**Files:** `apps/eval/src/guitarvis_eval/notes.py`,
`apps/eval/tests/test_notes.py`

Every headline is a ratio of two sums. Keeping `(numerator, denominator)` per
excerpt lets intervals and comparisons resample without recomputing.

- [ ] **Step 1: Failing tests** (append to `test_notes.py`).

```python
from guitarvis_eval.notes import oracle_pairs, parts


def test_parts_for_a_mixed_excerpt() -> None:
    t = [truth(0, 64, 5), truth(1, 60, 4), truth(2, 50, 2)]
    e = [placed(0, 64, 5), placed(1, 60, 3), placed(9, 40, 0)]
    p = parts(t, e, classify(t, e, [(0, 0), (1, 1)]), events=len(e))
    assert p["strict_tab_f1"] == (2 * 1, 3 + 3)
    assert p["placement_given_hearing"] == (1, 2)


def test_offset_aware_pair_needs_the_offset_within_tolerance() -> None:
    t = [truth(0, 64, 5, 1.0), truth(2, 60, 4, 1.0)]
    e = [placed(0, 64, 5, 1.05), placed(2, 60, 4, 0.2)]
    p = parts(t, e, classify(t, e, [(0, 0), (1, 1)]), events=len(e))
    assert p["note_f1_offset"] == (2 * 1, 4)


def test_oracle_pairs_use_exact_onset_and_pitch_and_pair_each_once() -> None:
    t = [truth(0, 64, 5), truth(0, 64, 4)]
    e = [placed(0, 64, 4), placed(0, 64, 5)]
    assert sorted(oracle_pairs(t, e)) == [(0, 1), (1, 0)]
```

- [ ] **Step 2:** Run; expect `ImportError`.
- [ ] **Step 3: Implement** (append to `notes.py`).

```python
from collections import defaultdict

OFFSET_FLOOR_SEC = 0.05
OFFSET_RATIO = 0.2


def oracle_pairs(
    truth: Sequence[TruthNote], placed: Sequence[TabNote]
) -> list[tuple[int, int]]:
    """Oracle mode's pairing: exact onset and pitch, preferring the same string
    so that two notes at one onset and pitch each find their own partner.
    Mirrors `metrics.oracle_string_tally`, which counts the same pairs."""
    free: dict[tuple[float, int], list[int]] = defaultdict(list)
    for index, tab in enumerate(placed):
        free[(tab.onset, tab.midi)].append(index)
    pairs: list[tuple[int, int]] = []
    for t, note in enumerate(truth):
        options = free.get((note.onset, note.midi), [])
        same = [i for i in options if placed[i].string == note.string]
        chosen = (same or options or [None])[0]
        if chosen is not None:
            options.remove(chosen)
            pairs.append((t, chosen))
    return pairs


def parts(
    truth: Sequence[TruthNote],
    estimated: Sequence[TabNote],
    records: Sequence[NoteRecord],
    *,
    events: int,
) -> dict[str, tuple[int, int]]:
    """(numerator, denominator) per metric, to be summed across excerpts.

    `events` is how many notes the transcriber produced, for the offset-aware
    note F1, which keeps note F1's denominator. Strict tab F1 uses the placed
    notes, which is what a user sees.

    The offset-aware figure filters the onset-matched pairs by offset. It is
    not mir_eval's own offset-aware matching, which may pair differently.
    """
    paired = [r for r in records if r.cls in ("correct", "wrong_string")]
    correct = sum(r.cls == "correct" for r in paired)
    within = sum(
        abs(r.offset_error)
        <= max(OFFSET_FLOOR_SEC, OFFSET_RATIO * truth[r.truth].duration)
        for r in paired
    )
    return {
        "strict_tab_f1": (2 * correct, len(truth) + len(estimated)),
        "placement_given_hearing": (correct, len(paired)),
        "note_f1_offset": (2 * within, len(truth) + events),
    }
```

  `parts` reads the matched pairs through the records. In full mode,
  `note_f1_offset`'s matched pairs are those between truth and the **placed**
  notes, so `events` here is the placed count; Task 5 passes the transcriber
  count only to the existing `note` key. If the two differ visibly in the
  first run, report the offset figure on the placed notes and say so in the
  README rather than mixing denominators.

- [ ] **Step 4:** Run; expect pass. `make check`.
- [ ] **Step 5:** Commit: `feat(015): metric parts, offset-aware pairs, oracle pairing`

## Task 4: Intervals and calibration

**Files:** `apps/eval/src/guitarvis_eval/stats.py`,
`apps/eval/tests/test_stats.py`

- [ ] **Step 1: Failing tests.**

```python
import pytest
from guitarvis_eval.stats import brier, ece, interval, paired_interval


def test_interval_brackets_the_pooled_ratio_and_is_reproducible() -> None:
    parts = [(8, 10), (9, 10), (7, 10), (10, 10), (6, 10)]
    low, high = interval(parts, seed=1)
    assert low <= 40 / 50 <= high
    assert interval(parts, seed=1) == (low, high)


def test_interval_of_identical_excerpts_is_a_point() -> None:
    assert interval([(1, 2)] * 6, seed=0) == (0.5, 0.5)


def test_interval_widens_with_spread() -> None:
    tight = interval([(8, 10)] * 10, seed=0)
    spread = interval([(1, 10), (10, 10)] * 5, seed=0)
    assert (spread[1] - spread[0]) > (tight[1] - tight[0])


def test_paired_interval_excludes_zero_for_a_consistent_gain() -> None:
    a = [(5, 10)] * 12
    b = [(8, 10)] * 12
    low, high = paired_interval(a, b, seed=0)
    assert low > 0


def test_paired_interval_refuses_different_excerpts() -> None:
    with pytest.raises(ValueError):
        paired_interval([(1, 2)], [(1, 2), (1, 2)])


def test_ece_is_zero_when_confidence_equals_accuracy() -> None:
    outcomes = [(0.9, True)] * 9 + [(0.9, False)]
    assert ece(outcomes, bands=10) == pytest.approx(0.0)


def test_ece_and_brier_for_a_confident_wrong_model() -> None:
    outcomes = [(0.95, False)] * 10
    assert ece(outcomes, bands=10) == pytest.approx(0.95)
    assert brier(outcomes) == pytest.approx(0.9025)
```

- [ ] **Step 2:** Run; expect `ModuleNotFoundError`.
- [ ] **Step 3: Implement.**

```python
"""Intervals and calibration, standard library only.

Excerpts are resampled, not notes: notes within an excerpt are correlated, so
resampling notes would give intervals that are too narrow.
"""

import random
from collections.abc import Sequence

DRAWS = 2000


def _ratio(parts: Sequence[tuple[float, float]]) -> float | None:
    den = sum(d for _, d in parts)
    return sum(n for n, _ in parts) / den if den else None


def _quantile(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def interval(
    parts: Sequence[tuple[float, float]], *, seed: int = 0, draws: int = DRAWS
) -> tuple[float, float] | None:
    """95% percentile interval of the pooled ratio, resampling excerpts."""
    if not parts:
        return None
    rng = random.Random(seed)
    samples = [
        r
        for _ in range(draws)
        if (r := _ratio([parts[rng.randrange(len(parts))] for _ in parts])) is not None
    ]
    return (_quantile(samples, 0.025), _quantile(samples, 0.975)) if samples else None


def paired_interval(
    a: Sequence[tuple[float, float]],
    b: Sequence[tuple[float, float]],
    *,
    seed: int = 0,
    draws: int = DRAWS,
) -> tuple[float, float] | None:
    """95% interval of (b − a), resampling the same excerpts in both runs.
    The two lists must describe the same excerpts in the same order."""
    if len(a) != len(b):
        raise ValueError("the two runs scored different numbers of excerpts")
    if not a:
        return None
    rng = random.Random(seed)
    diffs = []
    for _ in range(draws):
        pick = [rng.randrange(len(a)) for _ in a]
        ra, rb = _ratio([a[i] for i in pick]), _ratio([b[i] for i in pick])
        if ra is not None and rb is not None:
            diffs.append(rb - ra)
    return (_quantile(diffs, 0.025), _quantile(diffs, 0.975)) if diffs else None


def ece(outcomes: Sequence[tuple[float, bool]], *, bands: int = 10) -> float | None:
    """Expected calibration error over equal-width confidence bands."""
    if not outcomes:
        return None
    total = len(outcomes)
    error = 0.0
    for band in range(bands):
        low, high = band / bands, (band + 1) / bands
        members = [
            (c, ok)
            for c, ok in outcomes
            if low <= c < high or (band == bands - 1 and c == 1.0)
        ]
        if members:
            confidence = sum(c for c, _ in members) / len(members)
            accuracy = sum(ok for _, ok in members) / len(members)
            error += len(members) / total * abs(accuracy - confidence)
    return error


def brier(outcomes: Sequence[tuple[float, bool]]) -> float | None:
    if not outcomes:
        return None
    return sum((c - ok) ** 2 for c, ok in outcomes) / len(outcomes)
```

- [ ] **Step 4:** Run; expect pass. `make check`.
- [ ] **Step 5:** Commit: `feat(015): excerpt-resampled intervals, ECE and Brier`

## Task 5: Keep the pairs in the runner and summarise the new keys

**Files:** `apps/eval/src/guitarvis_eval/runner.py`,
`apps/eval/tests/test_full.py`, `apps/eval/tests/test_oracle.py`

- [ ] **Step 1: Failing tests.** In `test_oracle.py` and `test_full.py`, using
  the existing stub-stage helpers, assert on a one-excerpt run that
  `summarize([score])["all"]` contains `strict_tab_f1`,
  `placement_given_hearing`, `note_f1_offset` and `classes`, that each
  `classes` count sums to the truth plus the extra estimates, and that the
  **existing** keys (`string`, `note`) are equal to what they were before the
  change (pin them with the numbers the file already asserts).
- [ ] **Step 2:** Run; expect `KeyError`.
- [ ] **Step 3: Implement.**
  - `ExcerptScore` gains `records: tuple[NoteRecord, ...] | None = None` and
    `parts: dict[str, tuple[int, int]] | None = None`, both optional with a
    default like the existing fields.
  - `score_oracle`: `pairs = oracle_pairs(excerpt.notes, placed)`,
    `records = classify(excerpt.notes, placed, pairs)`,
    `parts(excerpt.notes, placed, records, events=len(placed))`.
  - `score_full`: reuse the `pairs` already computed from the placed notes
    (`runner.py`: `pairs = match_notes(excerpt.notes, placed)`); the
    transcriber's pairs (`heard`) stay only for the existing `note` and
    confidence bands.
  - `_total` sums `parts` per key into `{"num", "den", "rate"}` and sums class
    counts into `classes: {cls: n}`.
  - `summarize` adds, for the `all` group only, the 95% interval for each
    parts key via `stats.interval`, and the calibration block (Task 7).
  - `score_to_dict` adds `"parts"` for each excerpt (two integers per key), so
    a comparison can pair excerpts. It does **not** add the records.
- [ ] **Step 4:** Run the whole `apps/eval` suite. Expected: pass, with every
  pre-existing assertion unchanged.
- [ ] **Step 5:** `make check`; commit:
  `feat(015): score every note, report strict tab F1 and classes`

## Task 6: Versioned results and the per-note log

**Files:** `apps/eval/src/guitarvis_eval/notelog.py`,
`apps/eval/src/guitarvis_eval/results.py`,
`apps/eval/src/guitarvis_eval/__main__.py`,
`apps/eval/tests/test_notelog.py`, `apps/eval/tests/test_results.py`

- [ ] **Step 1: Failing tests.**
  - `test_notelog.py`: `write_log(name, excerpts, cache_dir)` writes a
    `.jsonl.gz` with one line per record (excerpt name, class, truth fields,
    estimate fields, errors); `read_log` returns the same rows; an
    unwritable `cache_dir` returns `None` and does not raise.
  - `test_results.py`: `write_results(..., note_log="x.jsonl.gz")` records it,
    and the payload has `"metrics_version": 2`; a file without the key reads as
    version 1 through `results.metrics_version(payload)`.
- [ ] **Step 2:** Run; expect failures.
- [ ] **Step 3: Implement.** The log path is
  `~/.cache/guitarvis/eval-notes/<results file stem>.jsonl.gz` (honouring
  `GUITARVIS_CACHE_DIR` if the repo already has one; check `sweep.py`'s cache
  lookup and follow it). `__main__.main` writes the log after `write_results`
  returns its path, then rewrites nothing: the results file already names the
  log because the name is derived from the path `write_results` is about to
  produce. Compute the stem first via a small helper in `results.py`.
- [ ] **Step 4:** Run; pass. `make check`.
- [ ] **Step 5:** Commit: `feat(015): metrics version and a per-note log in the cache`

## Task 7: Placement calibration

**Files:** `apps/eval/src/guitarvis_eval/runner.py`,
`apps/eval/tests/test_full.py`

- [ ] **Step 1: Failing test.** On the stub run, the `all` group has
  `calibration.note` and `calibration.placement`, each with `bands` (count and
  rate per band, as `precision_by_confidence` does), `ece` and `brier`, and
  both are `None`-safe on an excerpt with no matched notes.
- [ ] **Step 2:** Run; fail.
- [ ] **Step 3: Implement.** Note calibration: `(confidence, class == correct
  or wrong_string)` over the placed notes — a note is "right" if it matched.
  Placement calibration: `(confidence, class == correct)` over matched notes
  only. Build the outcome lists from `records` and `estimated[e].confidence`,
  so `ExcerptScore` must carry the confidences. Add
  `outcomes: tuple[tuple[float, bool, bool], ...]` per excerpt
  (confidence, matched, string-right) rather than re-reading the records, and
  sum them in `summarize`.
- [ ] **Step 4:** Run; pass. `make check`.
- [ ] **Step 5:** Commit: `feat(015): measure note and placement calibration`

## Task 8: Compare two runs

**Files:** `apps/eval/src/guitarvis_eval/compare.py`,
`apps/eval/tests/test_compare.py`, `Makefile`

- [ ] **Step 1: Failing tests** (build two result dicts in the test; read no
  repository path).
  - Same excerpts, run B better by one note per excerpt: the paired interval
    for `strict_tab_f1` is positive.
  - A file with no `parts` (an old one) is refused with an error that names
    the file and says it predates metrics version 2; the old keys (`string`,
    `note`) still compare as plain differences.
  - Different excerpt names or order: refused.
- [ ] **Step 2:** Run; fail.
- [ ] **Step 3: Implement** `compare.main(argv)`: load two paths, check names
  match, and print for each parts key the two rates, the difference and its
  paired interval. Add to the `Makefile`, beside `eval`:

```make
compare:
	uv run python -m guitarvis_eval.compare $(ARGS)
```

  and list it in `make help` and in CLAUDE.md's command line only if the
  maintainers want it there; leave CLAUDE.md alone in this task.
- [ ] **Step 4:** Run; pass. `make check`.
- [ ] **Step 5:** Commit: `feat(015): compare two results files, paired`

## Task 9: Print and document

**Files:** `apps/eval/src/guitarvis_eval/__main__.py`,
`eval/results/README.md`

- [ ] **Step 1:** Extend `_print_table` with the new rows (strict tab F1 with
  its interval, placement given hearing, offset-aware F1, class counts and
  rates, ECE for both). Print `n excerpts, one player` beside every interval
  on the `test` split.
- [ ] **Step 2:** In `eval/results/README.md`, define each new metric in the
  same terse form as the existing ones, state `metrics_version` and that older
  files are version 1, and name the per-note log's directory.
- [ ] **Step 3:** Run `make eval` (oracle) and check the printed table by eye
  against the numbers in `eval/results/2026-12-10-aa01768-oracle-test.json`:
  `string`, `baseline_string` and `overlaps` must be identical.
- [ ] **Step 4:** `make check`; commit: `docs(015): the new metrics and the results version`

## Task 10: The before-numbers

- [ ] **Step 1:** From a clean tree on this branch, run `make eval` and
  `make eval ARGS=--full` (needs `uv sync --extra eval-full` and
  `make eval-data ARGS=--audio`). Confirm each file's `dirty` is `false`.
- [ ] **Step 2:** Check the invariants the spec promises: in the full file the
  `note` and `string` blocks equal the 2026-12-10 `aa01768` full file; in the
  oracle file `string` and `baseline_string` equal that run's. If either
  differs, stop: something changed meaning.
- [ ] **Step 3:** Run `make compare ARGS="<2026-12-10 full> <new full>"` and
  confirm it refuses the old file's new keys with the message from Task 8,
  while comparing `string` and `note`.
- [ ] **Step 4:** Commit the two new results files:
  `eval: per-note metrics, before-numbers`
- [ ] **Step 5:** Write `docs/specs/015-eval-per-note/results.md`: the strict
  tab F1 with its interval, the class counts, placement and note ECE, the
  oracle-versus-full gap, and what surprised. Note that the test split is one
  player.
- [ ] **Step 6:** `make check` with `make services` running (CI sets
  `GUITARVIS_REQUIRE_SERVICES=1`). Tick this plan's boxes, then open the PR
  from the template, with the **Spec:** line.

## Review Focus

- `classify`: the order of classes and the greedy leftover pairing. A wrong
  rule here changes every later number without failing a test of the old ones.
- That no existing key changed meaning (Task 5, Task 10 Step 2).
- That nothing under `apps/eval/tests/` names the results directory.
- That the per-note log's name is derived from the results file's, including
  `-dirty`.
