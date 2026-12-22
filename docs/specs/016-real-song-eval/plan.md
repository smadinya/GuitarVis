# Real-song Test Set Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A second dataset in `apps/eval`, `--dataset real`, over 10–20
real-song excerpts with checked truth, built by sub-agents under three licence
tiers, with its first results file committed as the before-number for #41,
#42 and #43.

**Architecture:** Code first (Tasks 1–7): a loader, a manifest with split and
licence rules, a dataset switch in the runner with separation in front of
full mixes, an independent alignment gate, tab import, and the owner's
`real-add`. Then the build (Tasks 8–10): briefs, a sub-agent fan-out, the
owner's spot-check, and the first results file. Nothing under `apps/api`,
`packages/` or `web/` changes.

**Tech Stack:** Python 3.12, pytest. Standard library for the loader and
manifest. `librosa` (already in the worker's `ml` extra) for alignment,
imported lazily. `guitarpro` (PyGuitarPro) as an optional `real` extra on
`apps/eval` for Guitar Pro files.

**Spec:** [spec.md](spec.md)

## Global Constraints

- **Measured, never gated** (ADR 0004). `make real-check`, `real-add` and
  `real-data` are not in `make check`. No test under `apps/eval/tests/`
  contains the literal path `eval/results` and reads from it
  (`test_eval_never_gates_ci.py`); tests take paths as arguments and use
  `tmp_path`.
- **`local`-tier files are never committed** and never named in a committed
  file. Only an opaque id (`L01`) and a song id may appear.
- Seconds are authoritative; `pitch_of(string, fret, tuning) == midi` for every
  truth note; standard tuning only in v1.
- No edit under `apps/api`, `packages/` or `web/`. `apps/eval` may import the
  worker; the worker never imports `apps/eval`. `CACHE_VERSION` and the tab
  schema do not change, so `make schema` is not needed.
- Existing GuitarSet behaviour, flags and results files are unchanged;
  `--dataset guitarset` is the default.
- A missing figure means "not measured", never zero.
- Unit tests use tiny synthetic fixtures. None needs real audio, the network
  or the ML stack.
- Tune on `dev`, report `heldout`. Only clean (non-dirty) runs are committed.
- 015 (per-note records, strict tab F1) is a design only at the time of
  writing; the real-set code goes through `runner.score_oracle` and
  `score_full`, so it picks 015's metrics up when they land and does not wait
  for them.

## Review Focus

1. A truth note that starts or ends outside its window, or an excerpt with
   zero notes: the loader refuses it with the excerpt's id in the message.
   (Task 1)
2. A `local` audio file absent at run time (another machine, a fresh
   checkout): skipped and listed under `skipped` in the results file; a
   missing `open` or `own` file is an error before any transcription. (Task 3)
3. Two excerpts of one song in different splits, or a manifest `pair` that
   points at nothing: the manifest loader refuses. (Task 2)
4. A group with no excerpts, or one tier with only `local` rows: rates read
   "not measured", not 0 and not a crash. (Task 3)
5. A `local` title or path leaking into a committed file through an error
   message or a results row. (Tasks 2, 3)

---

## File structure

| File | Responsibility |
|---|---|
| `apps/eval/src/guitarvis_eval/real/__init__.py` | package docstring: what the set is and the tier rule |
| `apps/eval/src/guitarvis_eval/real/annotation.py` | annotation JSON → `Excerpt`; invariant and window checks |
| `apps/eval/src/guitarvis_eval/real/manifest.py` | manifest rows, tier and split rules, selection, paths |
| `apps/eval/src/guitarvis_eval/real/align.py` | independent tab-to-audio alignment and the pass threshold |
| `apps/eval/src/guitarvis_eval/real/tabimport.py` | MusicXML and Guitar Pro → annotation, tempo map → seconds |
| `apps/eval/src/guitarvis_eval/real/add.py` | `make real-add`: the owner's path for `own` takes |
| `apps/eval/src/guitarvis_eval/real/data.py` | `make real-data`: fetch `open` audio by md5; list what is missing |
| `apps/eval/src/guitarvis_eval/real/check.py` | `make real-check`: run the gate over the manifest |
| `apps/eval/src/guitarvis_eval/runner.py` | modify: optional separator in `score_full` |
| `apps/eval/src/guitarvis_eval/__main__.py` | modify: `--dataset`, tiers, opaque local rows |
| `eval/real/` | committed manifest, annotations, README |
| `docs/specs/016-real-song-eval/briefs/` | the sub-agents' briefs |

---

### Task 1: The annotation format and loader

**Files:**
- Create: `apps/eval/src/guitarvis_eval/real/__init__.py`, `real/annotation.py`
- Test: `apps/eval/tests/test_real_annotation.py`

**Interfaces:**
- Consumes: `guitarvis_eval.dataset.Excerpt`, `TruthNote`, `TruthChord`;
  `guitarvis_core.fretboard.pitch_of`; `STANDARD_TUNING` from where
  `runner.py` imports it.
- Produces:
  `class AnnotationError(Exception)`;
  `read_annotation(path: Path, *, excerpt_id: str, cell_label: str, duration: float) -> Excerpt`
  (`Excerpt.player` = id, `style` = `cell_label`, `chords` possibly empty).
  `duration` is the window length in seconds.

- [ ] **Step 1: Write the failing tests.** In `test_real_annotation.py`, using
  a `write_annotation(tmp_path, notes=…, chords=…, tuning=…)` helper:
  - `test_reads_notes_and_chords_in_seconds`: two notes and one chord come
    back as `TruthNote`/`TruthChord`, sorted by `(onset, string)`.
  - `test_refuses_a_note_whose_fret_does_not_make_its_pitch`:
    string 1 fret 7 with `midi=53` raises `AnnotationError`, message contains
    the excerpt id.
  - `test_refuses_a_note_outside_the_window`: onset 59.9 with duration 0.5 in
    a 60 s window, and a negative onset, both raise.
  - `test_refuses_zero_notes` and `test_refuses_nonstandard_tuning`
    (`["D2", …]`).
  - `test_accepts_no_chords`: `chords == []`.
- [ ] **Step 2: Run** `uv run pytest apps/eval/tests/test_real_annotation.py -v`.
  Expected: FAIL, import error.
- [ ] **Step 3: Implement `read_annotation`** in `real/annotation.py`. Check
  each note with `pitch_of(string, fret, tuning)`; compare tuning to
  `STANDARD_TUNING`; every error message starts with the excerpt id.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(eval): read a real-song annotation`.

---

### Task 2: The manifest, tiers and split

**Files:**
- Create: `real/manifest.py`
- Test: `apps/eval/tests/test_real_manifest.py`

**Interfaces:**
- Consumes: Task 1's `read_annotation`.
- Produces:
  ```python
  Tier = Literal["open", "own", "local"]
  RealSplit = Literal["dev", "heldout"]
  @dataclass(frozen=True)
  class Row:
      id: str; song: str; tier: Tier; split: RealSplit
      cell: Cell; pair: str | None
      window: tuple[float, float] | None   # None for local
      audio: AudioSource | None            # url, md5, license, attribution
  def real_dir() -> Path                    # $GUITARVIS_REAL_DIR else ~/.cache/guitarvis/real
  def load_manifest(path: Path) -> list[Row]
  def rows_for(rows: Sequence[Row], split: RealSplit) -> list[Row]
  def tuning_rows(rows: Sequence[Row]) -> list[Row]   # dev only; the only call sweep may use
  def annotation_path(row: Row, committed: Path, local: Path) -> Path
  def audio_path(row: Row, root: Path) -> Path
  ```
  `Cell` holds `instrument`, `tone`, `source`, `capture`.

- [ ] **Step 1: Write the failing tests** (`tmp_path` manifests):
  - `test_one_song_never_straddles_the_split`: two rows, same `song`,
    different `split` → `ManifestError`.
  - `test_a_pair_must_exist_and_be_solo`: dangling `pair`, or a pair whose
    cell `source` is `full_mix`, → `ManifestError`.
  - `test_open_rows_need_url_md5_license_attribution`; `own` rows need a
    window; `test_local_rows_carry_nothing_identifying`: a `local` row with
    `audio`, `window` or any key outside the allowed set → `ManifestError`.
  - `test_ids_are_unique`.
  - `test_tuning_rows_exclude_heldout`: `tuning_rows` returns dev only, and a
    list holding any heldout row passed in is filtered, never returned.
  - `test_annotation_path_puts_local_under_the_local_directory`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `load_manifest` with a closed key set per tier;
  unknown keys on a `local` row fail with the id only (never the value).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Privacy guard test**, `test_local_stays_out_of_git.py`:
  - `test_gitignore_covers_the_local_directory`: `git check-ignore -q
    eval/real/local/x.json` and `tmp/x` succeed.
  - `test_no_tracked_file_is_under_a_local_directory`: `git ls-files` has no
    path containing `/local/`.
  - Add `eval/real/local/` to `.gitignore`.
- [ ] **Step 6: Commit** `feat(eval): the real-song manifest, tiers and split`.

---

### Task 3: `--dataset real` in the runner

**Files:**
- Modify: `apps/eval/src/guitarvis_eval/runner.py` (`score_full`),
  `apps/eval/src/guitarvis_eval/__main__.py`, `results.py` (`write_results`
  takes `dataset`, defaults `"guitarset"`)
- Create: `real/results.py` (tier grouping, redaction, separation gap)
- Test: `apps/eval/tests/test_real_runner.py`

**Interfaces:**
- Consumes: Tasks 1–2; `Separator` from `guitarvis_core.contracts`
  (`isolate(path) -> SeparationResult` with `.stem_path`).
- Produces:
  `score_full(..., separator: Separator | None = None)`: with a separator the
  stem is `separator.isolate(audio).stem_path`; the transcriber reads the
  stem and the analyzer gets `(stem, audio)`. Without one, behaviour is
  unchanged.
  `real/results.py`: `group_by_tier(scores, rows) -> dict[str, list[ExcerptScore]]`,
  `redact(score_dict, row) -> dict` (local rows keep only `id` and numbers),
  `separation_gaps(scores, rows) -> list[dict]` (pairs with both scores).
  CLI: `--dataset {guitarset,real}`, `--split {test,dev,heldout}` where
  `real` accepts `heldout` (default) and `dev`; `--split test` under
  `--dataset real` is an error.

- [ ] **Step 1: Write the failing tests**, on fake transcriber, analyzer and
  separator, and a 2-row manifest in `tmp_path`:
  - `test_a_separator_feeds_the_transcriber_its_stem`: the fake transcriber
    records the path it was given; it is the stem, not the mix.
  - `test_without_a_separator_guitarset_behaves_as_before`.
  - `test_missing_local_audio_is_skipped_and_listed`; 
    `test_missing_open_audio_is_an_error_before_any_transcription`.
  - `test_local_rows_in_results_carry_only_id_and_numbers`: the serialized
    results contain neither the row's title nor any path; build a
    `local/index.json` with a title and assert it appears nowhere in the
    output string.
  - `test_empty_tier_reads_not_measured`: a tier with no scored excerpts is
    absent or `None`, not `0.0`.
  - `test_separation_gap_needs_both_scores`: a `pair` whose solo excerpt is
    unscored yields no gap row.
  - `test_results_name_carries_the_dataset`: file is
    `<date>-<sha>-real-<mode>-<split>.json`, with `"dataset": "real"` inside.
- [ ] **Step 2: Run** `uv run pytest apps/eval/tests/test_real_runner.py -v`.
  Expected: FAIL.
- [ ] **Step 3: Implement.** In `__main__.py` split `main` so the dataset
  chooses an `Excerpt` list plus an audio resolver; the scoring and printing
  path is shared. Full mode on `source: full_mix` rows builds a
  `DemucsSeparator(work_dir=…)` once (lazy import, in the same try block as
  `mir_eval`); `solo` and `phone` rows pass `separator=None`.
  Oracle mode needs no audio and runs for every tier.
- [ ] **Step 4: Run** the new tests and `uv run pytest apps/eval -q`.
  Expected: PASS, with the GuitarSet tests untouched.
- [ ] **Step 5: Commit** `feat(eval): score the real-song set`.

---

### Task 4: The alignment gate

**Files:**
- Create: `real/align.py`, `real/check.py`
- Test: `apps/eval/tests/test_real_align.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class Alignment: score: float; offset_s: float; drift_s: float; passed: bool
  ALIGNMENT_PASS: float          # fixed in Step 4, before any real excerpt
  def align(notes: Sequence[TruthNote], audio: Path) -> Alignment
  ```
  `check.py` exposes `main()` for `make real-check`: align every
  `open`/`own` row (and `local` rows from the local directory), write the
  result into each row's `truth.alignment`, and print failures by id.

- [ ] **Step 1: Write the failing tests** using librosa-free synthetic audio
  written with the `wave` module (a click at each truth onset, a pitched tone
  per note), marked `pytest.importorskip("librosa")`:
  - `test_a_correct_annotation_passes_with_zero_offset`.
  - `test_a_constant_shift_is_found`: truth shifted 0.25 s → `offset_s ≈ 0.25`
    (±0.03), still passes after applying it.
  - `test_wrong_notes_fail`: same clicks, wrong pitches → `passed` is False.
  - `test_wrong_tempo_fails`: onsets scaled by 1.15 → False.
  - `test_does_not_use_the_transcriber`: the module imports nothing from
    `guitarvis_worker.stages.transcription`.
- [ ] **Step 2: Run.** Expected: FAIL (or skipped without the ML extra; run
  with `uv sync --extra ml`).
- [ ] **Step 3: Implement `align`**: onset-strength cross-correlation for the
  global offset, then chroma-vs-expected-chroma DTW for drift; the score is
  the share of truth onsets with an audio onset within 80 ms after the offset.
- [ ] **Step 4: Fix `ALIGNMENT_PASS`.** Pick it from the gap between the
  passing and failing synthetic cases above, write the number and the reason in
  the module docstring, and commit it **before** any real excerpt is scored.
  Later changes need a new spec.
- [ ] **Step 5: Implement `check.main`**; add `real-check` to the Makefile
  next to `eval`, with the same "not part of `check`" comment.
- [ ] **Step 6: Commit** `feat(eval): an independent alignment gate`.

---

### Task 5: Tab import

**Files:**
- Create: `real/tabimport.py`
- Modify: `apps/eval/pyproject.toml` (extra `real = ["guitarpro>=0.9"]`)
- Test: `apps/eval/tests/test_real_tabimport.py`

**Interfaces:**
- Produces:
  `import_musicxml(path: Path, *, start_bar: int, end_bar: int) -> ImportedTab`;
  `import_guitarpro(path: Path, *, track: int, start_bar: int, end_bar: int) -> ImportedTab`;
  `ImportedTab(notes: list[TruthNote-with-fret], chords: list[TruthChord], tuning: list[str], tempo_map_note: str)`;
  `to_annotation_json(tab: ImportedTab, *, window_start: float) -> dict`
  (onsets shifted so the window starts at 0).

- [ ] **Step 1: Write the failing tests** on hand-written tiny MusicXML
  strings (and a tiny `.gp5` built in the test if `guitarpro` is installed,
  else skipped):
  - `test_beats_become_seconds_through_the_tempo_map`: 120 bpm, a quarter
    note on beat 2 → onset 0.5 s; a tempo change at bar 2 is honoured.
  - `test_string_and_fret_come_from_the_tab_not_the_pitch`: the same pitch on
    two strings imports to the tab's string.
  - `test_string_numbering_matches_tabdoc`: string 0 is the lowest.
  - `test_tied_notes_merge_into_one_duration`.
  - `test_a_capo_is_recorded_and_frets_stay_from_the_nut`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** MusicXML with `xml.etree.ElementTree` (no new
  dependency); Guitar Pro through `guitarpro`, imported lazily. Convert to
  seconds once, here, and store no beats anywhere (invariant 2).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(eval): import published tab as truth`.

---

### Task 6: `make real-add` and `make real-data`

**Files:**
- Create: `real/add.py`, `real/data.py`
- Modify: `Makefile` (targets `real-add`, `real-data`, `real-check`, in
  `.PHONY` and `help`)
- Test: `apps/eval/tests/test_real_add.py`, `test_real_data.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 4, 5; `download.md5_of`.
- Produces: `real_add.main(argv)`:
  `--id`, `--song`, `--audio PATH`, `--tab PATH | --annotation PATH`,
  `--cell instrument=…,tone=…,source=…,capture=…`, `--window START END`,
  `--tier {own,local}`, `--split {dev,heldout}`. `real_data.main(argv)` fetches
  every `open` row's audio into `real_dir()/audio/`, verifies md5, and lists
  `own` and `local` rows whose audio is absent.

- [ ] **Step 1: Write the failing tests** (`tmp_path` as both repo-side and
  cache-side roots, passed in):
  - `test_add_writes_annotation_and_row_for_an_own_take`: audio copied under
    the cache, annotation under the committed directory, a manifest row.
  - `test_add_local_writes_only_under_the_local_directory`: nothing under the
    committed directory changes except an opaque manifest row.
  - `test_add_refuses_an_existing_id` and `test_add_validates_with_the_loader`
    (a bad fret is refused and nothing is written).
  - `test_data_refuses_a_checksum_mismatch` (local `file://` URL) and
    `test_data_lists_missing_local_audio_by_id_only`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** both; `add` validates before it writes anything.
- [ ] **Step 4: Run** `uv run pytest apps/eval -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(eval): add takes and fetch audio for the real set`.

---

### Task 7: Docs and the full check

**Files:**
- Create: `eval/real/README.md`, `eval/real/manifest.json` (`[]`)
- Modify: `CLAUDE.md` (commands line, one "bite you" bullet),
  `docs/specs/010-tab-accuracy/future.md` (mark the section as picked up by
  016)

- [ ] **Step 1:** Write `eval/real/README.md`: the three tiers, the cache
  layout, how to supply `local` audio, the opaque-id rule, how to add an
  `own` take.
- [ ] **Step 2:** Run `make check`. Expected: PASS. Fix lint and types.
- [ ] **Step 3: Commit** `docs(016): the real-song set's layout and rules`.

---

### Task 8: The sub-agents' briefs

**Files:**
- Create: `docs/specs/016-real-song-eval/briefs/scout.md`, `collector.md`,
  `reviewer.md`, `cells.md`

- [ ] **Step 1:** Write `cells.md`: the reachable cells and which tiers can
  fill them (`open`: all except phone; `local`: electric and distorted full
  mixes first; `own`: phone and any gap), the minimum of two excerpts per
  cell, one of them heldout.
- [ ] **Step 2:** Write `scout.md`: input one cell; output a JSON list of 3–5
  candidates with source URL, **quoted licence text and its URL**, tab source
  URL and format, window, and a one-line reason it fits. Rules: licences are
  read from the page, never recalled; no download of commercial audio; for
  `local` candidates give title and artist in the **local file only**
  (`local/candidates.json`), never in a committed file or in a summary
  message beyond an opaque count.
- [ ] **Step 3:** Write `collector.md`: input one accepted candidate; run
  Task 5's importer; keep the tab's own strings and frets; no correction
  toward any transcriber output; write the annotation and a draft manifest
  row to the scratch directory, not the repo; `local` output goes to the
  local directory only.
- [ ] **Step 4:** Write `reviewer.md`: a fresh agent reads the annotation and
  the alignment report; checks tuning, capo, repeats the recording lacks, and
  folded-in harmony parts; returns `accept` or `reject` with a reason; never
  edits.
- [ ] **Step 5: Commit** `docs(016): briefs for the dataset's sub-agents`.

---

### Task 9: Build the set

This task runs the process; it writes no product code. The orchestrating
session assigns ids, songs and splits and writes the manifest. No sub-agent
sets its own split.

- [ ] **Step 1: Scouts.** One sub-agent per reachable cell, in parallel, each
  with `scout.md` and its cell. Collect the candidate lists.
- [ ] **Step 2: Owner checkpoint.** Show the owner the `open` candidates
  (licence quote and URL) and the count of `local` candidates; the owner
  approves, trims, and supplies audio for the `local` ones under the local
  directory. The orchestrator re-reads each `open` licence on its source page
  before accepting.
- [ ] **Step 3: Assign** ids, song ids (one per song), `split` by song (about
  a third heldout), and `pair` where a solo version of the same part exists.
- [ ] **Step 4: Collectors.** One sub-agent per accepted candidate, in
  parallel, with `collector.md`.
- [ ] **Step 5: Fetch and gate.** `make real-data`, then `make real-check`.
  Drop failures; do not repair them. If a cell falls below two excerpts, run
  Step 1 again for that cell only, or record the gap.
- [ ] **Step 6: Reviewers.** One fresh sub-agent per surviving excerpt, with
  `reviewer.md`. Drop rejects.
- [ ] **Step 7: Own takes.** If cells remain empty, tell the owner exactly
  which, and add their takes with `make real-add`.
- [ ] **Step 8: Add the rows and annotations to `eval/real/`** (`local` to the
  local directory only). Run `git status` and confirm nothing from `local/`
  is staged. Run `make check`. Commit `data(016): the real-song set`.

---

### Task 10: Spot-check and the first results

- [ ] **Step 1: Spot-check.** Ask the owner to listen to at least a quarter of
  the excerpts, every `local` one they are willing to, and to mark
  `spot_checked`. Failures send that cell back to Task 9 Step 5.
- [ ] **Step 2:** From a clean tree, run
  `make eval ARGS="--dataset real --full --split heldout"` then
  `--split dev`. Expected: two results files, `dirty: false`, with a
  `tiers` breakdown, `skipped` empty on the owner's machine, and local rows
  under opaque ids only.
- [ ] **Step 3: Leak check.** Search the results files and `git diff` for every
  title and artist in `local/index.json`. Expected: no match.
- [ ] **Step 4:** Commit the results files as the before-number
  (`data(016): first real-song results`). Open the PR from
  `.github/pull_request_template.md` with the **Spec:** line, and comment on
  #41, #42 and #43 with the file name. Note in #42 that this set, in every
  split, is excluded from fine-tuning data.

---

## Addendum (2026-12-22): dataset-backed `open` excerpts

The scouts found no song-level `open` candidates (no recording with a free
licence and a same-performance importable tab) except in research datasets
with their own string-level truth. The owner approved EGSet12 first, then
Guitar-TECHS, as the `open` tier. Both are single-player, so their excerpts
are not independent samples: the split is by `song`, and the results must say
so. Non-commercial datasets (GOAT, SynthTab, IDMT) stay out. Synthetic mixes
are out of scope (the spec lists SDR as a non-goal) and would need a new spec.

This closes the plan gap noted in the ledger: `real-add` only handled `own`
and `local`, so `open` rows were to be merged by hand. Task 11 gives it an
`open` tier.

### Task 11: EGSet12 truth and the `open` tier of `real-add`

**Files:**
- Create: `apps/eval/src/guitarvis_eval/real/jamsimport.py`
- Modify: `apps/eval/src/guitarvis_eval/real/add.py` (`--tier open`),
  `eval/real/README.md`
- Test: `apps/eval/tests/test_real_jamsimport.py`, extend
  `apps/eval/tests/test_real_add.py`

**Interfaces:**
- Consumes: `guitarvis_eval.dataset.read_jams(path) -> Excerpt` (six
  `note_midi` annotations, `data_source` = string index 0 = low E, onsets in
  seconds from the start of the audio; `Excerpt.duration` from
  `file_metadata.duration`); `real.annotation.read_annotation`;
  `real.manifest` rules; `real.add` helpers.
- Produces:
  `@dataclass(frozen=True) class JamsImport: annotation: dict; clipped: int; dropped: int`;
  `import_jams(path: Path) -> JamsImport`. The annotation dict is exactly
  what `read_annotation` accepts: standard tuning names, `capo: 0`, notes with
  `onset`, `duration`, `midi`, `string`, `fret` where
  `fret = midi - parse_pitch(tuning[string])`, empty `chords`. A note that
  starts at or after `duration` is dropped; one that ends after `duration` is
  clipped to it; both counts are returned. A fret outside 0–24 or a string
  outside 0–5 raises `JamsImportError`. `add.py` gains `--tier open` with
  `--url`, `--md5`, `--license`, `--attribution`, `--jams PATH` (a third truth
  source next to `--tab` and `--annotation`, mutually exclusive with them), and
  `--origin TEXT`. For `open`, `--audio` is the downloaded source file: its MD5
  must equal `--md5` (refuse otherwise, nothing written), it is cut to
  `--window` as for `own`, and the manifest row is the spec's open row with
  `audio {url, md5, license, attribution}` and `truth {origin, source: url,
  tempo_map_note: null, clipped, dropped}`. The id/song/cell rules from the
  final fix wave apply unchanged.

- [ ] **Step 1: Failing tests** for `import_jams` on a tiny JAMS written in
  the test (reuse `tests/guitarset_fixture.py`'s writer if it fits): fret
  derived from midi and string (string 1, midi 52 → fret 7); a note past
  `duration` dropped, one overrunning it clipped, counts returned; fret 30
  raises; the output round-trips through `read_annotation`. Tests for
  `real-add --tier open --jams`: MD5 mismatch refuses and writes nothing; a
  good run writes the annotation, the cut audio and an `open` row with licence
  and attribution; `--jams` with `--tab` is refused.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `import_jams` (reuse `read_jams`, do not re-parse
  JAMS) and the `open` tier.
- [ ] **Step 4: Run** `uv run pytest apps/eval -q`, `make lint`,
  `make typecheck`. Expected: PASS.
- [ ] **Step 5:** README: document `--tier open` and `--jams`. Commit
  `feat(eval): import JAMS truth and add open-tier excerpts`.

### Task 12: Guitar-TECHS truth (per-string MIDI) and archive members

Guitar-TECHS (Zenodo 14963133, CC BY 4.0, ICASSP 2025). `P3_music.zip`
(129,505,089 bytes, MD5 `071ba80aecf00f4a31fbd167b3f22198`) holds
`P3_music/midi/midi_NN.mid` and `P3_music/audio/{directinput,micamp}/*_NN.wav`
for NN = 01..12 (48 kHz stereo, same length as the MIDI within about a
second), one player. The MIDI (verified by inspection) is SMF type 1, 960
ticks per beat: track 0 carries the time signature and one `set_tempo`;
tracks 1 to 6 are named `e`, `B`, `G`, `D`, `A`, `E` (high to low), one
string each, channel 0 to 5 in that order, from a Fishman Triple Play
pickup. Fret = midi minus the open-string pitch. Frets are physical positions
from the nut, so a capo needs no special handling here. Excerpts 07, 08, 11
and 12 have 1 to 2 notes outside frets 0 to 24 (pickup or tuning errors, one
at -4): the importer refuses them, which leaves 01 to 06, 09 and 10. Excerpt
01 is 72.5 s, over the 60 s cap, so it needs a window. The task also settles a
structural problem: the audio lives inside a zip, so an `open` row needs to
name a member of an archive.

**Files:**
- Create: `apps/eval/src/guitarvis_eval/real/midiimport.py`
- Modify: `real/manifest.py` (optional `audio.member`), `real/add.py`
  (`--midi`, `--member`), `real/data.py` (archive sources),
  `apps/eval/pyproject.toml` (`mido>=1.3` in the `real` extra if it is not
  already a base dependency of `apps/eval`), `eval/real/README.md`
- Test: `apps/eval/tests/test_real_midiimport.py`, extend
  `test_real_add.py`, `test_real_data.py`, `test_real_manifest.py`

**Interfaces:**
- Consumes: Task 11's `JamsImport`-style result shape and `real-add --tier
  open`; `data.cut_window`; `annotation.read_annotation`; `fretboard.parse_pitch`.
- Produces: `class MidiImportError(Exception)`;
  `@dataclass(frozen=True) class MidiImport: annotation: dict; clipped: int; dropped: int`;
  `import_midi(path: Path, *, start: float = 0.0, end: float | None = None) -> MidiImport`.
  Track names map to strings `E`=0, `A`=1, `D`=2, `G`=3, `B`=4, `e`=5; the
  file is refused unless track 0 plus exactly those six names are present.
  Ticks become seconds through the tempo map in track 0 (handle several
  `set_tempo` events). A string sounds one note at a time: a `note_on` that
  arrives while that string's previous note is still sounding ends the
  previous note at the new onset (legato). A note still on at the end of the
  file ends at the file's end. Notes starting before `start` or at or after
  `end` are dropped; a note crossing `end` is clipped to it; onsets are
  shifted by `-start`; `clipped` and `dropped` are returned. Any fret outside
  0 to 24 raises `MidiImportError` naming the track and the count, never the
  note values of a local row (this importer is `open`-tier only). Output is
  exactly what `read_annotation` accepts (standard tuning names, `capo: 0`,
  no chords). Manifest `audio.member` (optional string): a path inside the
  archive at `audio.url`, validated as relative with no `..` and no absolute
  or drive prefix. `real-add --tier open --midi PATH` is a truth source beside
  `--jams`, `--tab` and `--annotation` (mutually exclusive, refused outside
  `open`); `--member PATH` (open only) says `--audio` is an archive whose MD5
  is `--md5`, and the excerpt is that member cut to `--window`. For `--midi`
  the window is also the truth window: `import_midi(start=window[0],
  end=window[1])`. `real-data` caches an archive once per MD5 under
  `source/<md5>.zip` (rows that share an archive download it once), reads the
  member with `zipfile` streaming (never `extractall`, never a path derived
  from the member name), and cuts it as for any other open row.

- [ ] **Step 1: Failing tests** for `import_midi` on a small SMF built in the
  test with `mido`: exact onset and duration in seconds at 120 bpm (960
  ticks per beat), a tempo change mid-file honoured, string from track name
  (track `E` gives string 0), legato truncation at the new onset, a dangling
  note ended at the file end, window start/end drop, clip and shift with
  counts, a fret 30 and a fret -1 refused, a file with a misnamed track
  refused, round trip through `read_annotation`. Tests for the archive
  member: a member path with `..` or a leading `/` is refused by the manifest
  loader and by `real-add`; `real-add --tier open --member ... --midi ...`
  with an MD5 of the zip writes the annotation, the cut audio and a row with
  `audio.member`; a wrong archive MD5 refuses with nothing written; `real-data`
  with a `file://` zip URL and two rows sharing it downloads once (assert the
  fetch count) and produces both cut excerpts; a zip-slip member name in a
  hostile archive is refused.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `midiimport.py`, the manifest key, the `add.py`
  options and the `data.py` archive path.
- [ ] **Step 4: Run** `uv run pytest apps/eval -q`, `make lint`,
  `make typecheck`. Expected: PASS.
- [ ] **Step 5:** README: `--midi`, `--member`, the archive cache. Commit
  `feat(eval): import per-string MIDI truth and archive members`.

### Task 13: Build the open set

Controller-run (like Task 9), per cell, with the briefs: assign ids and
songs, add each EGSet12 excerpt with `real-add --tier open --jams`, then
Guitar-TECHS excerpts, run `make real-data` and `make real-check`, drop
failures, review, record the gaps. The held-out split is by song, about a
third; because every EGSet12 song has the same player, the results file's
notes must say the open tier is single-player.
