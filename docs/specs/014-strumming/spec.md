# Strumming and Picking — Design

**Date:** 2026-12-10
**Status:** Draft for review
**Issue:** [#53](https://github.com/smadinya/GuitarVis/issues/53); it also
addresses the voicing switches in
[#25](https://github.com/smadinya/GuitarVis/issues/25)
**Parent spec:** [001-guitarvis-design](../001-guitarvis-design/spec.md)
**Builds on:** [004-fretboard-mapper](../004-fretboard-mapper/spec.md),
[006-tab-view-sync](../006-tab-view-sync/spec.md)
**Deferred ideas:** [future.md](future.md)

## Purpose

Someone learning a strummed song should read one chord shape and its rhythm.
Today they get hundreds of separately fingered notes, transcription errors
included, and a held chord can change fingering between strums.

This spec finds the strummed passages of a song, holds one shape for each
chord in them, and draws them as strums. Everything else stays as picked
notes. **One song can hold both and switch between them any number of times**,
so the decision is made per passage, never per song.

### Goals

- Mark each strummed passage in the tab document, in seconds.
- Within a passage, play a held chord the same way on every strum, and a
  chord that comes back the same way as before when the same notes are heard.
- Draw a strummed passage as its chord's shape on every strum. Label strummed and picked
  passages so a reader sees where the playing changes.
- Keep every note in the document, and one click away in the tab.

### Not goals

- **Stroke direction.** There are no ↓ or ↑ arrows and no direction field
  (see *Stroke direction is left out*).
- Naming a strumming pattern, muted strums, or fast strumming that sounds
  picked. All are later work in #53.
- Better chord names (#43), or a change to the mapper's costs or its interface.
- Reprocessing finished songs. Their documents have no strummed passages, and
  draw exactly as they do now.

### What would make it a failure

Hiding a picked line behind strums. A strum drawn as notes is cluttered but
correct; a melody drawn as a strum loses what the player came for. When the
evidence is thin, the passage is picked.

## Approaches

1. **Find passages before choosing frets.** Pool the notes that recur across a
   chord's strums and have the mapper finger the pool once. It smooths over
   missed notes and lets the hand move sensibly between passages, but it
   changes the mapper's interface.
2. **Tidy up after choosing frets.** Leave the mapper alone. A later step finds
   the strums and gives each chord the fingering the mapper already chose most
   consistently. It is smaller and safer, but it can only pick a shape the
   mapper found.
3. **Group strums in the web client.** No pipeline change, but the guitar views
   keep switching voicings, the evaluation cannot see it, and each new client
   repeats the work.

**Chosen: 2**, by the project owner. Approach 1 is to be tried separately
against this one's numbers; [future.md](future.md) says how.

## What was measured first

A throwaway prototype of approach 2 ran on GuitarSet's dev split (players
00–04). *Exact* is all 300 excerpts with the annotated pitches. *Transcribed*
is basic-pitch on 57 of them (38 comp, 19 solo). These are the prototype's
numbers, not results to quote elsewhere.

| | Exact, before → after | Transcribed, before → after |
|---|---|---|
| Comp: repeated pitches that change string while the chord holds | 135 → 88 of 9,910 | 79 → 51 of 1,659 |
| Comp: string accuracy | 83.1% → 83.2% | 77.1% → 77.4% |
| Comp: F1 of a strum's pitches against the truth, its own notes → the shape drawn for it | 0.993 → 0.934 | 0.826 → 0.810 |
| Comp: true chord changes inside a passage that start a new shape | 515 of 652 (79%) | 100 of 118 (85%) |
| Solo: string accuracy | 50.9% → 50.9% | 61.5% → 61.5% |
| Solo: time marked strummed | 0.3% | 0.0% |

- **The drawn shape costs a little pitch accuracy.** It stands in for every
  strum of its chord, so it cannot follow each one exactly. On transcribed
  audio, where a strum's own notes are noisy too, the loss is 1.6 points.
- **Mixed songs.** GuitarSet has none, so fourteen were made by joining a comp, a
  solo and the same comp again. No part of any solo was marked strummed.
- **Block chords look like strums.** 49% of the bossa nova comp time was marked
  strummed, though that style is fingerpicked. Notes plucked together and notes
  strummed together are the same in this data.
- **Singer-songwriter comps break up.** Only 18% of their time was marked, in
  about three short passages per excerpt. The rest stays picked notes, as today.
- **#25's suspected cause did not show up.** With `ring_weight=0`, switches
  were 5.4%, against 4.8% as shipped.

## Design

### Where it runs

A new helper, `apps/worker/src/guitarvis_worker/strumming.py`, runs after the
mapper and before loudness. Like `loudness.py`, it is not a stage: it imports
no stage, uses only the standard library and is not cached. No cached stage's
output changes, so `CACHE_VERSION` stays at 2.

If it raises, the pipeline logs it and carries on with the mapper's notes and
no strummed passages. The document gets no warning, because the tab is as
trustworthy as it is today.

The grouping of notes into onset groups exists twice already (the mapper's
`_group` and loudness's `_strums`). Loudness and this helper will share one
function. The mapper's copy stays: it groups `NoteEvent`s, and this work leaves
the mapper alone.

### Finding passages

Notes within `VOICING_WINDOW_SEC` (50 ms) of a group's first onset form one
onset group, as they do now. A group on at least three different strings is a
**strum**. Consecutive strums belong to one run when both hold:

- their onsets are at most 2.0 s apart;
- at most one other onset group falls between them.

A run of at least four strums is a strummed passage. It starts at its first
strum. It ends when its last strum's longest note ends or at the next onset
group, whichever comes first. So passages never overlap, and a picked note
after a passage is never inside it.

This is a rule over local runs with no song-wide setting, which is what lets
one song hold both kinds.

### One shape per chord

A chord change is read from the notes, because chord labels match on only half
of strummed frames (#43). The chord's *core* is the pitches in at least half of
its strums so far. Going through a passage, a strum starts a new chord when
either is true:

- **Something new stays and something old goes.** A pitch outside the core is
  in both this strum and the next, and a core pitch is in neither. The last
  strum of a passage has no next one and is judged alone.
- **Little is shared.** Fewer than half of the smaller of the two sets, this
  strum's pitches and the core, are in both.

The first test is what separates chords that share most of their notes. An
earlier draft had only the second, and it merged C with Am, G with Em and E
with Em, so the tab would have shown the wrong shape. Asking for two strums in
a row keeps one stray note from starting a chord. A chord that lasts one strum
and shares half its notes with the one before can still be missed.

The chord's **shape** comes from one of its strums:

1. Set aside pitches heard in fewer than a third of the chord's strums. They
   are likely ghosts, bleed or split notes.
2. Score each strum by how many of the chord's notes sit exactly where that
   strum puts its remaining notes. The highest score wins, and the earliest
   strum wins a tie. A strum with two notes on one string cannot win: the
   mapper can drop a note, and the regrouped notes may then mix two fingerings.
   Nor can a strum with fewer than three remaining notes.
3. The winner's remaining notes are the shape.
4. If an earlier chord in the passage has a shape with exactly the same
   pitches, use that shape's places instead, unless fewer of this chord's
   strums could be held on them than on its own shape.

A shape needs at least three notes. When no strum can win, the chord is dropped
and its strums stay picked notes. The passage splits there, and each remaining
piece must still have four strums.

### Holding it

In each strum, a note already on one of the shape's places stays. Any other
note whose pitch is in the shape moves to a free place with that pitch, the
lowest string first. If that would put two notes of the strum on one string, or
ask for more than the mapper lets a hand play (a span of four frets, and three
fingers beyond the index finger's barre), the strum keeps its fingering and is
left out of the document's strums, so it is drawn as ordinary notes. So is a
strum with no note on the shape. Every strum that is listed therefore has at
least one note exactly where `frets` says.

Only `string` and `fret` can change. Pitch, timing, confidence, and the number
and order of notes do not, so invariant 1 holds by construction, and the
pipeline's existing check still covers every note.

A note outside the shape keeps its place. Nothing is invented: a shape note
that a strum is missing is not added to `notes`.

### In the document

`TabDocument` gains one optional list, `strummed`, empty by default:

```
strummed: [ { t, dur,
              shapes: [ { t, dur,
                          frets: [3, 2, 0, 0, 0, 3],
                          strums: [ { t, note_ids: ["n_0012", …] } ] } ] } ]
```

- `frets` has one entry per string, lowest first. `null` is a string the shape
  does not play.
- `note_ids` lists every note of the strum, including those outside the shape.
- A shape lasts until the next shape starts, or the passage ends.
- Picked passages are not stored. They are everything else, so the two can
  never disagree.

Positions are seconds throughout. The change is additive, so `SCHEMA_VERSION`
stays at 1, with the caveat in the `tab-document` skill about clients that
validate against the bundled schema.

There is no passage confidence. Nothing has been measured that such a number
could honestly mean; each note still carries its own.

### In the tab

```
     strummed                          picked
     G               D
e |--3---3---3-3--|--2---2---2-2--|-----------0-----|
B |--0---0---0-0--|--3---3---3-3--|-----1-------3---|
G |--0---0---0-0--|--2---2---2-2--|---0-------------|
D |--0---0---0-0--|--0---0---0-0--|-2---------------|
A |--2---2---2-2--|---------------|-----------------|
E |--3---3---3-3--|---------------|-----------------|
```

- **Shape.** Every strum shows its chord's fret numbers, on every string of the
  shape, whichever of them were heard in that strum. Strums have no sustain
  bars. An earlier version drew the numbers once and then slashes. The project
  owner tried it on a real song and asked for the numbers on every strum.
- **Notes outside the shape** are not drawn when they are part of a strum.
- **Notes between strums**, such as a bass note, are drawn as ordinary notes.
- **Confidence.** A strum is as strong as its most confident note on the
  shape. The hidden-passage rule is unchanged and judges each note: a strum is
  hidden only when all its notes are.
- **Labels.** A row above the chords reads "strummed" over strummed passages
  and "picked" over the stretches between them that have notes. A picked label
  ends when its notes do, so it does not cover a silence before the next
  passage. A song with no strummed passage has no such row.
- **Strums / All notes.** A two-button switch in the header, shown only when the
  song has a strummed passage. "All notes" draws every note as today. The
  choice is remembered in the browser, and the default is "Strums".

The guitar views need no code. They read the notes, so a held chord stops
jumping between strings. They still light notes outside the shape, because
they show what was heard.

### Stroke direction is left out

A down-stroke reaches the low strings first, so note order could reveal it. On
the transcribed excerpts, the clearest quarter of strums gave the right
direction 80% of the time, and always guessing "down" gave 68%. A wrong arrow
teaches the wrong motion. A model that listens to the stem may do better
([future.md](future.md)). Adding an optional field to a strum later is additive.

## How it is judged

`make eval` gains, for both modes and per style:

- **held string accuracy**, beside the mapper's own, which is still reported
  unchanged so that old results stay comparable;
- **voicing switches**, before and after holding. Take each pair of neighbouring
  onset groups that both have at least three notes and whose first onsets have
  the same performed-chord label. Of the pitches in both, count those that
  change string. A smaller group between two others breaks the pair. Groups are
  formed once, from the mapper's notes;
- **drawn pitches**: each listed strum's F1 against the true notes starting from
  50 ms before to 100 ms after it, for its own notes and for its shape;
- **chord changes caught**: of neighbouring strums in a passage whose performed
  chords differ, the share where the second starts a new shape;
- **time marked strummed**, as a share of the excerpt.

None of it gates CI
([ADR 0004](../../decisions/0004-evaluation-is-measured-not-gated.md)).

The values above ship as they are, with no tuning sweep: the prototype already
meets these conditions on dev. The held-out player is run once, **before** the
document and web work starts. Work goes on only if, in both modes:

- comp voicing switches fall;
- string accuracy is no more than 0.5 points lower in comp or in solo;
- comp drawn-pitch F1 is no more than 0.08 below the strums' own notes;
- at least 70% of comp chord changes are caught;
- at most 2% of solo time is marked strummed.

If one is missed, the work stops there and the numbers go to the project owner.

A person then checks one real song that has both strummed and picked parts,
by ear: the shapes follow the chord changes, each change of playing is marked
within about a bar, and no picked line is drawn as strums.

## Risks

- **Block chords are called strums.** Accepted for now. The shape and rhythm
  are still right; only the word "strummed" is wrong.
- **A melody over strums can disappear.** A changing top note inside full
  strums is outside the shape, so "Strums" does not draw it. "All notes" does.
- **Some chord changes are missed.** About one in five on dev, and the tab then
  shows the old shape for too long. "All notes" still shows what was heard.
- **Missed notes break runs.** About one true strum in five had fewer than
  three transcribed notes. The run rule tolerates one such group at a time.
  On full-band songs it is worse: most of Wonderwall's strumming is missed
  (#61).
- **A slow strum can count as two.** One that takes over 50 ms to cross the
  strings splits into two half chords (#60).
- **A shape can be consistently wrong.** It can only be one the mapper found.
  That is the main reason to try approach 1.

## Left to the builder

Names inside modules, and how the strip's drawing code is divided.
