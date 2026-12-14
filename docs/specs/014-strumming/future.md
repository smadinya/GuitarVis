# Strumming and picking — later iterations

**Spec:** [014 — Strumming and picking](spec.md)

## Try next: find the passages before choosing frets

This is approach 1 in the spec. The project owner asked for it to be tried
separately, to see whether it is more accurate than what 014 ships.

**The idea.** Find passages and chord changes from the `NoteEvent`s, before
stage 4. For each chord, pool the pitches that recur across its strums and give
the mapper the pool as one voicing. Each strum then takes its places from it.

**Why it might be better.**

- 014 can only choose a shape the mapper found in a single strum. A pool can
  contain a full chord that no one strum was transcribed with.
- The mapper's search would see one voicing per chord, so the hand would move
  sensibly from a picked line into the chord and out again. 014 changes frets
  after that search is over.

**What it costs.** `FretboardMapper.assign(notes, tuning)` needs an optional
input for held voicings, or the pipeline must pool notes before the call and
spread the places back afterwards. The second leaves the contract alone, so try
it first. The `pipeline-stage` skill's rules apply either way.

**How to compare.** On its own branch and spec, with 014's passage rule and
metrics unchanged, so that only the choice of shape differs:

1. Tune on dev. Run `make eval` in both modes on the held-out player once.
2. Compare held string accuracy, voicing switches and drawn-pitch F1 with 014's
   committed results, for comp and solo.
3. Adopt it if comp string accuracy rises by more than 0.5 points with no more
   voicing switches, and solo holds within 0.5 points. Otherwise keep 014 and
   record the numbers here.

## Stroke direction from a model

Note onsets are too coarse to show direction (the spec has the numbers). A
small model that listens to the stem around each strum could do better.

- **Labels exist.** GuitarSet annotates each string's onsets, so the true order
  in which a strum reaches the strings can be computed. Dev has about 3,400
  strums on four or more strings, roughly two thirds of them down-strokes.
- **The bar.** Show an arrow only above a confidence at which it is right far
  more often than the 68% that always guessing "down" gives. That confidence
  is measured, as `HIDE` and `FULL` were.
- **Caution.** GuitarSet is clean and acoustic. Real songs need their own check
  (#40).

## Telling block chords from strums

Plucked block chords are marked strummed. The same per-string timing that gives
direction would separate them: a strum spreads across the strings, and a pluck
does not.
