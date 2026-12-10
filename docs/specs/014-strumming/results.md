# Strumming and picking — held-out results

**Spec:** [014 — Strumming and picking](spec.md), *How it is judged*

GuitarSet's held-out player (05): 30 comp and 30 solo excerpts, in two modes.
*Exact* uses the annotated pitches and *transcribed* uses the audio. It was run
twice:

1. At `aa01768`, before any document or web work, to decide whether to go on.
2. At `73f1530`, after a code review found bugs in the code the first run had
   scored. The project owner approved it. No value was tuned between the two.

**The second run describes the code that ships.** Every condition is met in both
runs and both modes.

## First run, at `aa01768`

- Exact: [2026-12-10-aa01768-oracle-test.json](../../../eval/results/2026-12-10-aa01768-oracle-test.json)
- Transcribed: [2026-12-10-aa01768-full-test.json](../../../eval/results/2026-12-10-aa01768-full-test.json)

Every condition is met in both modes, so the work went on.

| Condition (held-out player) | Exact | Transcribed |
|---|---|---|
| Comp voicing switches fall | Met: 39 → 27 of 2,322 | Met: 57 → 45 of 1,818 |
| Comp string accuracy at most 0.5 points lower | Met: 73.96% → 73.67%, 0.29 lower | Met: 65.44% → 65.46%, 0.02 higher |
| Solo string accuracy at most 0.5 points lower | Met: 45.48% → 45.48% | Met: 42.19% → 42.19% |
| Comp drawn-pitch F1 at most 0.08 below the strums' own | Met: 0.997 → 0.969, 0.028 lower | Met: 0.833 → 0.830, 0.003 lower |
| At least 70% of comp chord changes caught | Met: 150 of 174 (86.2%) | Met: 125 of 136 (91.9%) |
| At most 2% of solo time marked strummed | Met: 0.0% | Met: 0.0% |

## Second run, at `73f1530`

- Exact: [2026-12-10-73f1530-oracle-test.json](../../../eval/results/2026-12-10-73f1530-oracle-test.json)
- Transcribed: [2026-12-10-73f1530-full-test.json](../../../eval/results/2026-12-10-73f1530-full-test.json)

| Condition (held-out player) | Exact | Transcribed |
|---|---|---|
| Comp voicing switches fall | Met: 39 → 27 of 2,322 | Met: 57 → 46 of 1,818 |
| Comp string accuracy at most 0.5 points lower | Met: 73.96% → 73.67%, 0.29 lower | Met: 65.44% → 65.62%, 0.18 higher |
| Solo string accuracy at most 0.5 points lower | Met: 45.48% → 45.48% | Met: 42.19% → 42.19% |
| Comp drawn-pitch F1 at most 0.08 below the strums' own | Met: 0.997 → 0.969, 0.028 lower | Met: 0.833 → 0.830, 0.003 lower |
| At least 70% of comp chord changes caught | Met: 150 of 174 (86.2%) | Met: 125 of 136 (91.9%) |
| At most 2% of solo time marked strummed | Met: 0.0% | Met: 0.0% |

Three fixes changed the scored code. A strum is no longer moved onto a shape
when no hand could play the result. A returning chord keeps its own shape when
that holds more of its strums. A strum with too few notes no longer costs its
chord a shape.

With exact pitches the numbers are the same as in the first run. When
transcribed, 8 more strings are right and one more pitch switches string.

## What the fixes did on dev

Comp, 150 excerpts, before (`b9737a1`) and after (`73f1530`). These runs were
not committed, as dev runs are not.

| Comp on dev | Exact, before | Exact, after | Transcribed, before | Transcribed, after |
|---|---|---|---|---|
| Voicing switches | 127 → 80 | 127 → 84 | 212 → 140 | 212 → 160 |
| String accuracy | 82.98% → 83.09% | 82.98% → 83.08% | 79.31% → 79.35% | 79.31% → 79.34% |
| Drawn-pitch F1 | 0.993 → 0.934 | 0.993 → 0.934 | 0.821 → 0.800 | 0.821 → 0.800 |
| Chord changes caught | 516 of 652 | 517 of 652 | 356 of 445 | 356 of 445 |

The fixes give back some of the steadiness: on transcribed audio, holding now
removes 52 switches where it removed 72. With exact pitches the whole difference
comes from two strums that no hand could have played on their shape. The
transcribed difference was not traced.

## Reading them

- With exact pitches, holding a shape costs comp 19 correct strings of 6,536.
  Dev gained 0.1 points instead.
- No solo passage was marked strummed, so solo's unchanged string accuracy
  follows from that and is not separate evidence.
- 59% of comp time was marked strummed with exact pitches, and 49% when
  transcribed.

## The dev check before the first run

Dev, exact pitches, 300 excerpts. The shipped code against the prototype in
the spec:

| Comp | Prototype | Shipped code |
|---|---|---|
| Voicing switches | 135 → 88 of 9,910 | 127 → 80 of 9,903 |
| String accuracy | 83.1% → 83.2% | 83.0% → 83.1% |
| Drawn-pitch F1 | 0.993 → 0.934 | 0.993 → 0.934 |
| Chord changes caught | 79% | 79.1% |

Solo time marked strummed was 0.4%, against the prototype's 0.3%. The small
differences were not traced. The fall in switches is the same, 47.
