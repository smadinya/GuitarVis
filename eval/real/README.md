# The real-song set (spec 016)

Excerpts of real recordings with ground-truth tab, for what GuitarSet cannot
show: full mixes, separation bleed, distortion, electric guitar. Design:
[`docs/specs/016-real-song-eval/spec.md`](../../docs/specs/016-real-song-eval/spec.md).
Measured, never gated: none of these targets is part of `make check`.

## Three tiers

| Tier | What it is | Audio | Annotation | Manifest row |
|---|---|---|---|---|
| `open` | Licensed for redistribution | fetched by URL, MD5 pinned | `eval/real/annotations/` (git) | full, with `window`, `audio`, `truth` |
| `own` | Our own recordings | supplied by `make real-add` | `eval/real/annotations/` (git) | full, with `window` |
| `local` | Commercial songs, on one machine | local only | `<cache>/local/annotations/` | opaque: `id`, `song`, `pair`, `tier`, `split`, `cell` |

`eval/real/manifest.json` lists every excerpt. It is `[]` until the first take
is added.

## Cache layout

`~/.cache/guitarvis/real/`, or `$GUITARVIS_REAL_DIR` (`--real-dir` on the
add/check/data tools, `--data-dir` on `make eval`):

- `audio/<id>.wav`: the excerpt, already cut. Annotation onsets are
  window-relative.
- `source/`: downloaded `open` sources, before cutting.
- `local/annotations/<id>.json`, `local/index.json` (id to title and window),
  `local/alignment.json` (gate results for local rows).

## The local tier stays out of git

Nothing that names a local song is committed: its manifest row has an opaque
id (`L1`, not a title), no window, no URL, no truth. Titles, source paths and
windows live only in `local/index.json`. Errors and output name the id and
nothing else. Use opaque ids for every `local` row; `song` is an opaque key
too.

## Add a take

`make real-add ARGS="..."`. Needs ffmpeg. Everything is checked before
anything is written. Flags:

- `--id`, `--song`, `--audio SOURCE`, `--cell instrument=..,tone=..,source=..,capture=..`,
  `--tier open|own|local`, `--split dev|heldout`, `--window START END` (all required).
  `--pair ID` names the solo excerpt a full mix pairs with.
- Truth, one of `--annotation FILE.json`, `--jams FILE.jams` (EGSet12: fret
  is derived from the MIDI value and string; notes past the file's duration are
  dropped or clipped and counted in the row's `truth`), `--midi FILE.mid`
  (Guitar-TECHS, open only: six string tracks named e, B, G, D, A, E; fret is
  MIDI minus the open string; legato overlaps end at the next onset; a fret outside 0-24
  refuses the file; `--window` also cuts the truth, and a note whose onset is before the window
  start is dropped even if it sounds into the window; needs `--extra real`), or `--tab FILE` (Guitar Pro or
  MusicXML) with `--bars FIRST LAST`. For Guitar Pro, `--track N` picks the
  track.
- `--tab-start SECONDS` is **required with `--tab`**. It is on the tab's own
  clock, from the first imported bar. `--window` is seconds in the source
  recording. They are different clocks; do not copy one into the other.
- Repeats, tied-in notes and non-standard parts are refused. `--allow-repeats`
  lets repeats through.
- `--tier open` also needs `--url`, `--md5`, `--license`, `--attribution` and
  `--origin` (and they are refused on other tiers). `--audio` is the
  downloaded source file: its MD5 must equal `--md5` or nothing is written.
  The window is cut into `audio/<id>.wav`; for an EGSet12 excerpt use the whole
  file, `--window 0 DURATION`.
- `--member PATH` (open only) says `--audio` is an archive whose MD5 is `--md5`
  (`--url` is the archive's URL); the excerpt is that member cut to `--window`.
  The member is a relative path with no `..`; it is streamed out of the zip,
  never extracted by name. The row records it as `audio.member`.
- `--title T` (local only) goes to `local/index.json`.

```
make real-add ARGS="--id O3 --song S2 --audio take.wav --tab song.gp5 \
  --bars 5 8 --tab-start 0.0 --window 12.0 28.0 --tier own --split dev \
  --cell instrument=electric,tone=clean,source=solo,capture=studio"
```

To supply `local` audio, add it with `--tier local`: it cuts the window into
`audio/<id>.wav` and writes the annotation and index under `local/`.

## Fetch, gate, score

```
make real-data                     # fetch open audio, cut windows
                                   # (an archive is cached once per MD5 as
                                   # source/<md5>.zip and shared by its rows)
make real-check                    # align annotations to audio (needs --extra ml)
make eval ARGS="--dataset real --full --split heldout"
```

`real-check` records each result in the manifest (`local` rows go to
`local/alignment.json`) and exits 1 on any failure. The alignment threshold is
fixed in `apps/eval/src/guitarvis_eval/real/align.py`; changing it needs a new
spec. `--full` needs `uv sync --extra eval-full`. Without `--full` the oracle
mode runs.

## Held-out rule

Tuning reads `dev` only. `heldout` is what gets reported and committed. A
song never straddles the split. Fine-tuning data for #42 must exclude every
excerpt in this set, `dev` and `heldout` alike.
