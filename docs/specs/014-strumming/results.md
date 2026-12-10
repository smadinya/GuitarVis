# Strumming and picking — held-out results

**Spec:** [014 — Strumming and picking](spec.md), *How it is judged*

GuitarSet's held-out player (05): 30 comp and 30 solo excerpts, run once in
each mode at commit `aa01768`, before any document or web work. *Exact* uses
the annotated pitches and *transcribed* uses the audio.

- Exact: [2026-12-10-aa01768-oracle-test.json](../../../eval/results/2026-12-10-aa01768-oracle-test.json)
- Transcribed: [2026-12-10-aa01768-full-test.json](../../../eval/results/2026-12-10-aa01768-full-test.json)

**Every condition is met in both modes, so the work goes on.**

| Condition (held-out player) | Exact | Transcribed |
|---|---|---|
| Comp voicing switches fall | Met: 39 → 27 of 2,322 | Met: 57 → 45 of 1,818 |
| Comp string accuracy at most 0.5 points lower | Met: 73.96% → 73.67%, 0.29 lower | Met: 65.44% → 65.46%, 0.02 higher |
| Solo string accuracy at most 0.5 points lower | Met: 45.48% → 45.48% | Met: 42.19% → 42.19% |
| Comp drawn-pitch F1 at most 0.08 below the strums' own | Met: 0.997 → 0.969, 0.028 lower | Met: 0.833 → 0.830, 0.003 lower |
| At least 70% of comp chord changes caught | Met: 150 of 174 (86.2%) | Met: 125 of 136 (91.9%) |
| At most 2% of solo time marked strummed | Met: 0.0% | Met: 0.0% |

## Reading them

- With exact pitches, holding a shape costs comp 19 correct strings of 6,536.
  Dev gained 0.1 points instead.
- No solo passage was marked strummed, so solo's unchanged string accuracy
  follows from that and is not separate evidence.
- 59% of comp time was marked strummed with exact pitches, and 49% when
  transcribed.

## The dev check before it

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
