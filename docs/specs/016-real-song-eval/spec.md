# Real-song Test Set — Design

**Date:** 2026-12-22
**Status:** Implemented for the open tier (PR #73); local and own excerpts pending (issue #68)
**Issue:** [#40](https://github.com/smadinya/GuitarVis/issues/40)
**Builds on:** [001-guitarvis-design](../001-guitarvis-design/spec.md),
[010-tab-accuracy](../010-tab-accuracy/spec.md) (its
[real-song review](../010-tab-accuracy/real-songs.md) and
[future.md](../010-tab-accuracy/future.md#a-real-song-test-set-with-ground-truth)),
[015-eval-per-note](../015-eval-per-note/spec.md),
[ADR 0004](../../decisions/0004-evaluation-is-measured-not-gated.md)
**Needed by:** #41 (noise), #42 (fine-tuning), #43 (chords), #45 (phone-mic takes)

## Purpose

Every accuracy number in `eval/results/` comes from GuitarSet: clean, solo,
acoustic guitar, recorded close, and partly in basic-pitch's training data. The
app's real input is full mixes after separation, electric and distorted guitar,
and soon phone-mic practice takes. Spec 010's real-song review counted notes and
confidence on nine songs but could not say which notes were right.

This spec builds a **small real-song set with ground truth** and a second
dataset in `apps/eval`, scored with the same metrics as GuitarSet. Its first
results file is the before-number for #41, #42 and #43.

### Goals

- **10–20 excerpts**, 20–60 s each, with checked notes (onset, offset, pitch,
  string, fret) and chord spans.
- **Coverage of what GuitarSet lacks:** acoustic and electric; clean and
  distorted; full mix (through separation) and solo guitar; phone-mic takes.
- **Three provenance tiers**, tracked per excerpt and enforced by the tooling
  (see [Licence tiers](#licence-tiers)).
- **A held-out part** that tuning and fine-tuning never see.
- **One command** — `make eval ARGS="--dataset real --full"` — scores the set
  and writes a results file, using the metrics 015 defined.
- **A first measure of separation quality**, as the score gap between a
  separated full mix and a solo reference (see
  [Separation](#separation-quality)).
- **A repeatable build process** run mostly by sub-agents, with a hard
  alignment gate in place of an ear they don't have.

### Non-goals

- A benchmark for others. The set is sized to tell 5-point changes from noise,
  not to rank systems.
- Source-separation metrics such as SDR. They need isolated stems. See
  [Separation](#separation-quality).
- Chord recognition beyond the labels the harness already scores.
- Retraining or tuning anything. #42 does that; this spec only protects the
  held-out part from it.

### Anti-goals

- Committing, publishing or redistributing commercial audio, or a tab or
  annotation derived from a commercial song, in any form.
- A set whose truth is "what the pipeline already outputs". An excerpt is
  never truth because our own transcriber agrees with it.
- A gate. Per ADR 0004, nothing here is reachable from `make check`.

## Constraints

- **Measured, never gated.** `make eval` stays out of `make check`. Tests for
  the loader, manifest checks and alignment code run in `make check` on tiny
  synthetic fixtures. They need no real audio.
- **Seconds are authoritative** (invariant 2). Truth notes are stored in
  seconds, whatever the source tab's tempo map said.
- **`pitch_of(string, fret, tuning) == note.midi`** (invariant 1) holds for
  every truth note. The loader refuses an excerpt that breaks it.
- **`apps/eval` may import the worker.** It already does. `apps/api` must not.
- **No schema change.** The truth format is an eval-side file, not the tab
  document, so `make schema` is not involved.

## Licence tiers

Every excerpt has exactly one tier, recorded in its manifest row. The tier
decides where its files may live.

| Tier | Audio | Truth annotation | Where it lives |
|---|---|---|---|
| `open` | CC-licensed or public-domain recording | tab from an open source, or written by us | **Committed** annotation; audio fetched by URL and checksum |
| `own` | our own take (including phone mic) | written by us | Annotation **committed**; audio small enough to commit, else object storage |
| `local` | commercial recording, supplied by the user | tab found for a commercial song, or written by hand from one | **Never committed.** Gitignored directory only |

The rule for `local`, as the owner stated it: **commercial songs and their tabs
are not published.** They stay on the owner's machine and are marked as local
in every place they appear.

What a `local` excerpt leaves in the repo:

- A manifest row carrying an opaque id (`L01`), an opaque song id, its tier,
  its style cell and its split. No title, artist, URL, window or tab. The mapping from id to song
  lives in the user's local directory.
- A line of numbers in the committed results file, under its opaque id, and
  in the aggregates. Nothing that identifies the song.

A test in `make check` fails if a `local` annotation, or anything under the
local directory, is tracked by git or appears in a committed results file by
name.

## Approaches

### Where truth and audio come from

**A. Openly licensed material only.** Clean to publish and reproducible, but
distorted electric full mixes with a matching published tab are scarce, so the
set would miss the material that matters most.

**B. Commercial songs, audio supplied locally.** Best coverage of what the app
sees. The set can't be reproduced by anyone else, and committed annotations
derived from commercial transcriptions are a licensing risk.

**C. A first, B for gaps, plus the owner's own takes.** *Chosen by the owner.*
Sub-agents fill the style grid from `open` material first, and add `local`
excerpts only for cells `open` can't fill. The owner records `own` takes by
hand as needed. This is the only option that covers the grid while keeping the
licensing line explicit.

### Who builds it

Sub-agents do the research and build the `open` and `local` sets, under the
procedure below. The owner builds `own` takes. This is the owner's decision.

## The set

### The grid

Material varies on four axes. A cell is a combination; not every cell is
reachable by every tier.

| Axis | Values |
|---|---|
| Instrument | acoustic · electric |
| Tone | clean · distorted |
| Source | solo guitar · full mix |
| Capture | studio / line · phone mic (`own` only) |

Target: every reachable cell has at least two excerpts, and at least one of
those is held out. 10–20 excerpts in total. If a cell can't be filled from the
tiers available, the spec records it as a gap rather than stretching a
neighbouring cell.

Every excerpt is a single contiguous window of 20–60 s, chosen so that the
guitar is audible and playable as tab: no more than one guitar part, no
drum-only passages longer than a few seconds.

### Layout

Committed, in `eval/real/`:

```
eval/real/
├── manifest.json            one row per excerpt, all tiers (local rows opaque)
├── annotations/
│   └── <id>.json            open and own excerpts only
└── README.md                how to fill the local directory
```

Not committed, under `~/.cache/guitarvis/real/` (or `$GUITARVIS_REAL_DIR`):

```
audio/<id>.<ext>             fetched (open), copied (own), supplied (local)
local/annotations/<id>.json  the local tier's truth
local/index.json             id → title/artist/window, for the owner only
```

The repo's `.gitignore` and a `make check` test keep `local/` out of git.

### Manifest row

```json
{
  "id": "O03",
  "song": "S07",
  "pair": "O05",
  "tier": "open",
  "split": "heldout",
  "cell": {"instrument": "electric", "tone": "distorted",
           "source": "full_mix", "capture": "studio"},
  "window": {"start": 41.0, "end": 78.5},
  "audio": {"url": "…", "md5": "…", "license": "CC BY 4.0",
            "attribution": "…"},
  "truth": {"origin": "published tab", "source": "…",
            "alignment": {"score": 0.87, "offset_s": 0.12, "passed": true},
            "spot_checked": true}
}
```

`audio.url`, `license` and `attribution` are required for `open`, absent for
`local`. `song` is an opaque id shared by every excerpt of one song; the split is
assigned per `song`. `pair` is optional: the id of a solo-guitar excerpt of
the same part, used for the separation measure. `local` rows carry only `id`,
`song`, `pair`, `tier`, `split` and `cell`.

### Annotation format

One JSON file per excerpt, read by a standard-library reader in the same style
as `dataset.py`:

```json
{
  "tuning": ["E2", "A2", "D3", "G3", "B3", "E4"],
  "capo": 0,
  "notes": [{"onset": 1.52, "duration": 0.31, "midi": 52, "string": 1, "fret": 7}],
  "chords": [{"start": 1.50, "end": 3.10, "label": "E:min"}]
}
```

- `string` is 0 for the lowest string, as in `tabdoc.Note`.
- Tuning is standard in v1, because the mapper assumes it; the loader refuses
  anything else. `fret` is from the nut. A capo is refused in v1: Guitar Pro stores frets
  relative to the capo, so importing one would shift every note. Revisit in a new spec.
- Chord labels use the same vocabulary the GuitarSet reader already maps.
- The loader verifies `pitch_of(string, fret, tuning) == midi` for every note,
  and that notes lie in the window.

### Split

Each excerpt is `dev` or `heldout`, assigned **when it is added**, from its
song (not its excerpt, so two windows of one song never straddle the split),
and never changed afterwards. About a third go to `heldout`.

- `make eval --dataset real` scores `heldout` by default, as GuitarSet scores
  player 05; `--split dev` scores the rest.
- `make sweep` and any tuning command read `dev` only. The real-set loader
  refuses to give them `heldout` rows.
- #42's fine-tuning data must exclude every excerpt in this set, whatever its
  split. Say so in #42's spec.

## Building the set

A sub-agent cannot hear audio, so the procedure replaces listening with three
checks: a licence check, a programmatic alignment, and a human spot-check.

### Roles

Run as a fan-out per phase. Each sub-agent gets one cell (or one candidate) and
a written brief; none sees the held-out rule's reasons or the scores. Results
come back as files, not summaries.

1. **Scouts, one per reachable cell.** Find 3–5 candidate excerpts each. For
   `open`: a recording with a verified CC or public-domain licence (read from
   the source page, not recalled) and a published tab in a machine-readable
   form. For `local`: a commercial song that fits the cell and has a published
   tab, with the window. Output: a candidate list with source URLs and licence
   evidence.
2. **Tab collectors, one per accepted candidate.** Obtain the tab and convert
   it to the annotation format. They keep the tab's own structure (strings,
   frets, rhythm) and convert beats to seconds using the tab's tempo map, then
   record the conversion in the manifest. They do not "correct" the tab to
   match the pipeline's output.
3. **Alignment gate** (code, not an agent). See below.
4. **Reviewer, one fresh agent per excerpt.** Reads the annotation and the
   alignment report and looks for what the gate can't see: wrong tuning or
   capo, a section the tab repeats but the recording doesn't, a harmony part
   the tab folds in. It may reject an excerpt. It may not edit the annotation.

The orchestrating session assigns split and ids, and holds the manifest. No
sub-agent sets its own split.

### Alignment gate

`make real-check` (not in `make check`; it needs audio) aligns each
annotation to its audio with a method independent of the transcriber under test:
onset-strength cross-correlation for a global offset, then chroma DTW for drift.
It reports a score, an offset and a drift. An excerpt **passes** when the score
clears a threshold fixed before the first excerpt is scored, and a
recorded offset is applied to the annotation. Failing excerpts are dropped, not
repaired by hand.

This catches wrong sections, wrong tempo maps and mislabeled windows. It does
not catch a wrong fret that has the right pitch, which is why the loader's
pitch check and the human spot-check exist, and why the limit is stated in
[Risks](#risks).

### Human spot-check

The owner listens to a sample — at least a quarter of the excerpts, always
including every `local` one the owner is willing to check — and marks
`spot_checked`. The set isn't called done until the sample passes. A failure
in the sample sends that excerpt's whole cell back to the gate.

### Owner-built `own` takes

The owner records a take and writes its tab. A small `make real-add` command
takes the recording and either a Guitar Pro / MusicXML file or hand-written
annotation JSON, validates it with the same loader and gate, and adds a
manifest row. Sub-agents are not involved; the command is the whole of the
owner's path. Phone-mic takes use `capture: phone`. The same takes will serve
#45.

## Scoring

### The dataset interface

`apps/eval` gains a small dataset boundary so `--dataset guitarset` (default,
unchanged) and `--dataset real` both produce the `Excerpt` the runner already
consumes, plus its audio path. 015's per-note records, strict tab F1, offset-aware F1,
intervals and calibration apply unchanged.

### Full mode runs separation first

On GuitarSet, full mode feeds mono mic audio straight to transcription. On the
real set, an excerpt whose `source` is `full_mix` goes through the worker's
separation stage first, as production does. Solo and phone-mic excerpts skip it.
**Deviation:** production separates every upload, but the runner separates only
`full_mix` rows, so solo rows measure the transcriber on the raw recording.
Separating clean solo guitar should cost close to nothing (#56), and Demucs is
not deterministic (#29). Oracle mode (truth notes into the mapper) works for
every tier without audio, as it does today.

### Separation quality

There is no isolated stem for a commercial mix, so SDR is out of scope. The
set measures separation by effect: for any song where a solo-guitar version
exists (an `own` take of the same part, or an `open` solo recording), report
the score gap between the separated and unseparated runs. Where there is no
pair, the harness reports no separation figure rather than an invented one.

### Results

Results are written to `eval/results/` as GuitarSet's are, with `dataset:
real`, `split` and a `tiers` breakdown. The file carries:

- aggregates over the whole split, and over each tier;
- per-excerpt rows for `open` and `own`;
- for `local`, rows under the opaque id only.

A `make check` test confirms a results file contains no `local/index.json`
content.

## Consequences

- #41, #42 and #43 get a before-number on material that resembles the app's
  input. The first results file is that number.
- GuitarSet and real-set numbers will differ, probably a lot. That is the
  purpose, not a regression.
- The set is small. Numbers carry 015's intervals, and wide ones. A change
  smaller than the interval is not evidence.
- `local` rows make the committed results non-reproducible by anyone but the
  owner. The `open` and `own` rows are reproducible from the manifest alone.

## Risks

- **A fret that is wrong but has the right pitch** passes the gate and the
  loader. Published tab is itself sometimes wrong. The spot-check and the
  reviewer reduce this; nothing removes it. Strict tab F1 on this set measures
  agreement with a published tab, not with the player's hands.
- **Scarcity of `open` electric/distorted material with tab.** Likely to leave
  cells empty or filled by `local`. The spec accepts gaps over loosened
  licensing.
- **Licence misreads by a sub-agent.** Scouts must quote the licence text and
  URL, and the orchestrator re-checks `open` rows before they are added.
- **Alignment threshold is a judgement.** It is fixed before scoring, recorded
  in the manifest, and revisited only by a new spec.
- **Leakage into #42.** A convention, not a mechanism: the real-set loader
  can refuse `heldout` to tuning code but can't police a training script.
- **Demucs is not deterministic (#29).** Full-mode numbers on full mixes will
  move run to run; the intervals should say so.

## Left to the builder

- The alignment method's exact parameters and the pass threshold, within the
  constraint that the threshold is set before scoring.
- The reader for Guitar Pro / MusicXML input, and which libraries it uses,
  provided `apps/api` still imports none of it.
- The final excerpt count and the cell table, within 10–20 and the coverage
  target above.

## Calls made without the owner

Marked for review. All can be reversed.

1. Split by song, about one third `heldout`.
2. `local` rows in the committed manifest carry opaque ids only.
3. SDR left out; separation measured as a score gap where a pair exists.
4. Alignment by onset cross-correlation plus chroma DTW, independent of the
   transcriber under test.
5. Alignment is a `make real-check` target outside `make check`; only fixture
   tests run in CI.
6. `make real-add` is the owner's path for `own` takes.
7. Audio cache at `~/.cache/guitarvis/real/`, matching GuitarSet's.
