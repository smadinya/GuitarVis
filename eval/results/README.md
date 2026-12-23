# Evaluation results

Tracked metric history. Each run of `make eval` writes a dated file here, and
those files are committed, because the point is comparing runs over time.

One file per run: `<date>-<commit>-<mode>-<split>.json`, where mode is
`oracle` or `full` and split is `test` or `dev`. Only `test` results belong
here; `dev` runs are for tuning and are not committed. A file whose `dirty`
field is `true` measured uncommitted code, and its name ends in `-dirty` so it
never overwrites a clean run. Rerun from a clean tree before committing.

Real-set results (`*-real-*`) carry the chord caveat in `eval/real/README.md`:
their chord figures are computed against "no chord" and mean nothing.

**This directory is deliberately not gitignored.** It looks generated. It is
not disposable.

Metrics, per the design spec:

- **note F1** — an onset within 50ms with the correct pitch counts as a hit.
  Scored on the transcriber's output, before the mapper drops anything.
- **string accuracy** — of correctly-pitched notes, the share placed on the
  right string. In oracle mode a note the mapper dropped counts as wrong.
- **chord accuracy** — frame-wise agreement with the ground-truth chord, on a
  100ms grid. Frames whose chord has no major/minor reading (sus, dim, aug,
  power chords) are left out, since the analyzer cannot name them.
- **same-string overlaps** — placed notes starting on a string whose previous
  note still sounds more than 30ms later, per 1000 placed notes. The truth
  scores zero. Oracle mode also reports the baseline's.

Under `strumming`, what holding one shape per chord gains and costs (spec 014):

- **held string accuracy** — string accuracy after holding. `string` above
  still scores the mapper's own notes, so old files stay comparable.
- **voicing switches** — pitches repeated by neighbouring onset groups of three
  or more notes, under one performed chord, that change string, before and
  after holding.
- **drawn-pitch F1** — a listed strum's pitches against the true notes from
  50ms before it to 100ms after, averaged over strums: its own notes, then the
  shape drawn for it. Strums with no true note in that time are skipped.
- **chord changes caught** — of neighbouring strums in a passage whose
  performed chords differ, the share where the second starts a new shape.
  Changes to or from no chord are not counted. Each strum's chord is read 30ms
  after it starts, since a strum can come just before its annotation.
- **time marked strummed** — strummed passages as a share of the excerpts' time.

These numbers are measured, never gated. No CI job may read them.
