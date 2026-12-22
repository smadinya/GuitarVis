# Collector brief

You turn ONE accepted candidate into truth for the real-song test set. Read
`docs/specs/016-real-song-eval/spec.md` ("Annotation format", "Building the
set") and `eval/real/README.md`. The orchestrator gives you: the candidate, an
assigned `id` and `song` (opaque, like `O3` / `S2`, `L1` / `S5`), the cell, the
split, and a scratch directory.

## Rules
- Keep the tab's own strings, frets and rhythm. Convert beats to seconds
  through the importer's tempo map and store no beats. **Never** change a
  note to agree with any transcriber output or with what you think you hear.
- The importer refuses repeats, a capo and non-standard tuning. If it refuses,
  report the refusal; do not work around it.
- `window_start` is on the TAB's clock (seconds from the first imported bar);
  the recording's `window` is on the SOURCE's clock. They differ. Choose
  `window_start` so annotation time 0 is the first sample of the cut excerpt:
  find where the selected bars begin in the recording and compute the
  difference; state your reasoning in the notes. The alignment gate will check
  it later — but do not guess.

## Open candidates
1. Download the recording into the scratch directory, compute its MD5.
2. Import the tab with the importer (run through `uv run python`):
   `guitarvis_eval.real.tabimport.import_musicxml(path, start_bar=, end_bar=)`
   or `import_guitarpro(path, track=, start_bar=, end_bar=)`, then
   `to_annotation_json(tab, window_start=...)`. Write the JSON to
   `<scratch>/<id>.json`.
3. Write `<scratch>/<id>.row.json`: a manifest row exactly as the spec's
   "Manifest row" shows (`id`, `song`, `pair`, `tier: open`, `split`, `cell`,
   `window`, `audio` {url, md5, license, attribution — licence and attribution
   copied from the page}, `truth` {origin, source, tempo_map_note}). Leave
   `truth.alignment` out; the gate writes it.
4. Do not touch `eval/real/` or run `real-add`; the orchestrator merges your
   files.

## Local candidates
Run `make real-add ARGS="--tier local --id L1 --song S5 --audio <path> --tab
<tab> --tab-start <s> --bars FIRST LAST --cell instrument=...,tone=...,source=...,capture=studio
--window START END --split dev|heldout --title '<title>'"` (flags are in
`eval/real/README.md`). It writes only the local directory and an opaque row.
The owner supplies the audio path. Print only the opaque id. Your final message
must not contain a title, artist, path or window.

## Report
Under 15 lines: id, status (`ready` / `refused` + the importer's refusal), the
`window_start` reasoning in one or two lines, scratch paths. No local content.
