# Strumming and Picking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Find the strummed passages of a song, hold one shape per chord in
them, and draw them as a shape and slashes, with picked passages left as notes.

**Architecture:** A pure helper in the worker runs after the fretboard mapper.
It moves strum notes onto a held shape and returns the passages. The tab
document carries them in a new optional list, and the web client turns that
list into strums to draw. Evaluation comes before the document and web work and
decides whether they happen.

**Tech Stack:** Python 3.12 (standard library only in the helper), Pydantic,
pytest; TypeScript, React, canvas, vitest.

**Spec:** [spec.md](spec.md)

> **Changed after the plan was carried out:** every strum now shows its shape's
> fret numbers. The slashes, and the 2 s rule for repeating the numbers, in Tasks
> 5 and 6 are gone. The spec's *In the tab* is current.

## Global Constraints

- `pitch_of(string, fret, tuning) == note.midi` for every note, always.
- Positions are seconds. Nothing is stored or decided by bar or beat.
- No stroke direction anywhere: no arrows, no field.
- `stages/fretboard.py`, `FretboardMapper` and `MapperCosts` do not change.
  `CACHE_VERSION` stays 2 and `SCHEMA_VERSION` stays 1.
- The helper imports no stage and needs no `ml` extra.
- Values: 50 ms group window (`VOICING_WINDOW_SEC`), 3 strings to a strum,
  2.0 s between strums, 1 group between strums, 4 strums to a passage, ½ for the
  core and for sharing, ⅓ for recurring pitches, 3 notes to a shape, 2 s before
  the tab repeats a shape's numbers. They are not tuned.
- Evaluation never gates CI. No test reads the results directory.
- Generated files (`schema/`, `web/src/types/`) come from `make schema` only.
- User-facing text, exactly: `strummed`, `picked`, `Strums`, `All notes`.
- Work on branch `014-strumming`. End commit messages with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A finished song's old document has no `strummed` list.** It draws as it
   does today, with no switch and no label row (Tasks 5 and 7).
2. **The switch is clicked while the song is paused.** The tab repaints at once,
   not at the next play (Task 7).
3. **A strum sits on the edge of an unclear passage.** It shows if any of its
   notes would (Task 5).
4. **The tuning does not have six strings.** `frets` has one entry per string,
   and the client ignores an entry with no string to draw on (Tasks 2 and 5).
5. **The helper crashes on a real song.** The job still finishes, with the
   mapper's notes and no passages (Task 4).

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `apps/worker/src/guitarvis_worker/onsets.py` | create: group placed notes by onset | 1 |
| `apps/worker/src/guitarvis_worker/loudness.py` | modify: use `onsets.py` | 1 |
| `apps/worker/src/guitarvis_worker/strumming.py` | create: runs, chords, shapes, holding | 1, 2 |
| `apps/eval/src/guitarvis_eval/strumming.py` | create: the strumming metrics | 3 |
| `apps/eval/src/guitarvis_eval/runner.py`, `__main__.py` | modify: score, sum and print them | 3 |
| `packages/core/src/guitarvis_core/tabdoc.py` | modify: `Strum`, `Shape`, `StrummedPassage` | 4 |
| `apps/worker/src/guitarvis_worker/pipeline.py` | modify: run the helper, fill the document | 4 |
| `web/src/strums.ts`, `web/src/song.ts` | create / modify: what the tab draws, read once | 5 |
| `web/src/tab/layout.ts` | modify: draw strums and the label row | 6 |
| `web/src/player/StrumSwitch.tsx` | create: the switch and its memory | 7 |
| `web/src/player/Header.tsx`, `Player.tsx`, `web/src/tab/TabStrip.tsx`, `web/src/styles.css` | modify: wire the mode through | 7 |

---

### Task 1: Find runs of strums

**Files:**
- Create: `apps/worker/src/guitarvis_worker/onsets.py`, `apps/worker/src/guitarvis_worker/strumming.py`
- Modify: `apps/worker/src/guitarvis_worker/loudness.py:46,61-82`
- Test: `apps/worker/tests/strum_fixture.py` (create), `apps/worker/tests/test_strumming.py` (create)

**Interfaces:**
- Produces: `onset_groups(notes: Sequence[TabNote]) -> list[list[int]]` in
  `onsets.py`: indices into `notes`, each group in onset order.
- Produces: `strum_runs(notes: Sequence[TabNote], groups: Sequence[Sequence[int]]) -> list[list[int]]`
  in `strumming.py`: each run is the indices into `groups` of its strums.
- Produces: the test helpers below, which Tasks 2 and 4 import. `apps/eval`
  tests copy what they need, because the two test folders share no modules.

- [x] **Step 1: Write the fixture**

```python
"""Strummed and picked notes in standard tuning, for tests."""

from guitarvis_core.contracts import TabNote

OPEN = (40, 45, 50, 55, 59, 64)
G, C, D, EM, AM = "320003", "x32010", "xx0232", "022000", "x02210"


def pick(t: float, string: int, fret: int, dur: float = 0.4) -> TabNote:
    return TabNote(t, dur, OPEN[string] + fret, string, fret, 0.9)


def strum(t: float, frets: str) -> list[TabNote]:
    """One strum, low string first and 5 ms a string. `x` is not played."""
    return [
        pick(t + 0.005 * string, string, int(fret))
        for string, fret in enumerate(frets)
        if fret != "x"
    ]


def strums(start: float, *chords: str) -> list[TabNote]:
    """One strum of each chord, half a second apart."""
    return [
        note for i, chord in enumerate(chords) for note in strum(start + 0.5 * i, chord)
    ]
```

- [x] **Step 2: Write the failing tests** in `test_strumming.py`

```python
def runs(notes: list[TabNote]) -> list[list[int]]:
    return strum_runs(notes, onset_groups(notes))


def test_four_strums_make_a_run_and_three_do_not() -> None:
    assert runs(strums(0, G, G, G, G)) == [[0, 1, 2, 3]]
    assert runs(strums(0, G, G, G)) == []


def test_an_arpeggio_is_not_strummed() -> None:
    assert runs([pick(0.2 * i, i % 6, 0) for i in range(24)]) == []


def test_a_run_breaks_at_a_gap_over_two_seconds() -> None:
    first = strums(0, G, G, G, G)  # the last strum starts at 1.5
    assert len(runs(first + strums(3.5, G, G, G, G))) == 1
    assert len(runs(first + strums(3.6, G, G, G, G))) == 2


def test_one_group_between_strums_is_allowed_and_two_are_not() -> None:
    first, second = strums(0, G, G, G, G), strums(2, G, G, G, G)
    assert runs([*first, pick(1.75, 0, 3), *second]) == [[0, 1, 2, 3, 5, 6, 7, 8]]
    assert len(runs([*first, pick(1.7, 0, 3), pick(1.8, 1, 2), *second])) == 2
```

- [x] **Step 3: Run them to see them fail**

Run: `uv run pytest apps/worker/tests/test_strumming.py -v`
Expected: collection error, no module `guitarvis_worker.onsets`

- [x] **Step 4: Move `_strums` out of `loudness.py`** into `onsets.py` as `onset_groups`, body unchanged. Its docstring keeps the notes on anchoring and on groups that can differ from the mapper's voicings. `loudness.py` imports it, and its unused imports go.

- [x] **Step 5: Implement `strum_runs`** with module constants `MIN_STRINGS = 3`, `MAX_GAP_SEC = 2.0`, `MAX_BETWEEN = 1`, `MIN_STRUMS = 4`. A strum is a group on at least `MIN_STRINGS` *different* strings. Gaps are measured between groups' first onsets. The module docstring says what `loudness.py`'s does: not a stage, stdlib only, and why it runs after the mapper, with a link to the spec.

- [x] **Step 6: Run the tests**

Run: `uv run pytest apps/worker/tests/test_strumming.py apps/worker/tests/test_loudness.py -v`
Expected: PASS, with `test_loudness.py` unedited

- [x] **Step 7: Commit**: `git add apps/worker && git commit -m "feat(014): find runs of strums in placed notes"`

---

### Task 2: One shape per chord

**Files:**
- Modify: `apps/worker/src/guitarvis_worker/strumming.py`
- Test: `apps/worker/tests/test_strumming.py`

**Interfaces:**
- Consumes: `onset_groups`, `strum_runs`, the Task 1 fixture.
- Produces, all in `strumming.py` and all frozen dataclasses:

```python
class Strum:            onset: float; notes: tuple[int, ...]   # indices into the notes
class Shape:            onset: float; duration: float
                        frets: tuple[int | None, ...]          # one per string, low first
                        strums: tuple[Strum, ...]              # never empty
class StrummedPassage:  onset: float; duration: float; shapes: tuple[Shape, ...]
class StrummingResult:  notes: list[TabNote]; passages: list[StrummedPassage]

def hold_shapes(notes: Sequence[TabNote], string_count: int) -> StrummingResult
```

`result.notes` has the same length and order as `notes`, so an index means the
same note in both.

- [x] **Step 1: Write the failing tests**

```python
def frets(text: str) -> tuple[int | None, ...]:
    return tuple(None if fret == "x" else int(fret) for fret in text)


def shown(notes: list[TabNote]) -> list[list[tuple[int | None, ...]]]:
    """Each passage's shapes, in order."""
    return [[s.frets for s in p.shapes] for p in hold_shapes(notes, 6).passages]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (G, EM),
        (C, AM),
        (EM, C),
        ("320033", D),
        (D, "xx0231"),
        ("x02220", AM),
        ("022100", EM),  # major to minor
    ],
)
def test_chords_that_share_notes_are_told_apart(first: str, second: str) -> None:
    notes = strums(0, *[first] * 4, *[second] * 4)
    assert shown(notes) == [[frets(first), frets(second)]]


def test_one_stray_note_does_not_start_a_chord() -> None:
    notes = strums(0, G, G, G, G)
    notes[6:12] = strum(0.5, "320005")
    assert shown(notes) == [[frets(G)]]


# Am's E3 and A3 a string lower, as the mapper sometimes places them.
DRIFTED = [pick(1.0, 1, 7), pick(1.01, 2, 7), pick(1.015, 4, 1), pick(1.02, 5, 0)]


def test_a_drifting_strum_is_moved_onto_the_shape() -> None:
    notes = [*strums(0, AM, AM), *DRIFTED, *strum(1.5, AM)]
    held = hold_shapes(notes, 6).notes

    assert [(n.string, n.fret) for n in held[10:14]] == [(2, 2), (3, 2), (4, 1), (5, 0)]
    # Only the string and the fret may change, and the pitch still agrees.
    assert [replace(n, string=0, fret=0) for n in held] == [
        replace(n, string=0, fret=0) for n in notes
    ]
    assert all(pitch_of(n.string, n.fret, STANDARD_TUNING) == n.midi for n in held)


def test_a_strum_that_cannot_take_the_shape_is_left_as_notes() -> None:
    # A3 belongs on the G string, but a stray E4 holds that string.
    odd = [pick(1.0, 1, 0), pick(1.0, 2, 7), pick(1.0, 3, 9), pick(1.0, 5, 0)]
    result = hold_shapes([*strums(0, AM, AM), *odd, *strums(1.5, AM, AM)], 6)

    assert result.notes[10:14] == odd
    [passage] = result.passages
    onsets = [s.onset for s in passage.shapes[0].strums]
    assert onsets == pytest.approx([0.005, 0.505, 1.505, 2.005])


def test_a_chord_that_returns_is_played_the_same_way() -> None:
    low = [(1, 3), (2, 2), (3, 0), (4, 1)]
    high = [(0, 8), (1, 7), (2, 5), (3, 5)]  # the same four pitches
    notes = [
        *[pick(0.5 * i, s, f) for i in range(2) for s, f in low],
        *strums(1, D, D),
        *[pick(2 + 0.5 * i, s, f) for i in range(2) for s, f in high],
    ]
    assert shown(notes) == [[frets("x3201x"), frets(D), frets("x3201x")]]


def test_one_song_holds_strummed_and_picked_passages() -> None:
    line = [pick(2 + 0.25 * i, 4, i % 5) for i in range(8)]
    notes = [*strums(0, G, G, G, G), *line, *strums(4, D, D, D, D)]
    result = hold_shapes(notes, 6)

    first, second = result.passages
    assert (first.onset, second.onset) == (0.0, pytest.approx(4.01))
    assert first.onset + first.duration <= line[0].onset
    assert result.notes[24:32] == line


def test_a_passage_ends_at_the_next_onset_or_its_last_note() -> None:
    notes = strums(0, G, G, G, G)
    [alone] = hold_shapes(notes, 6).passages
    assert alone.duration == pytest.approx(1.925)  # the high string ends last
    [cut] = hold_shapes([*notes, pick(1.7, 4, 3)], 6).passages
    assert cut.duration == pytest.approx(1.7)


def test_frets_has_an_entry_for_every_string() -> None:
    [passage] = hold_shapes(strums(0, G, G, G, G), 7).passages
    assert passage.shapes[0].frets == (3, 2, 0, 0, 0, 3, None)


def test_input_order_does_not_matter_and_is_kept() -> None:
    notes = strums(0, G, G, G, G)[::-1]
    result = hold_shapes(notes, 6)
    assert result.notes == notes
    assert result.passages[0].shapes[0].frets == frets(G)


def test_nothing_strummed_changes_nothing() -> None:
    assert hold_shapes([], 6) == StrummingResult([], [])
    line = [pick(0.3 * i, 5, i % 5) for i in range(12)]
    assert hold_shapes(line, 6) == StrummingResult(line, [])
```

- [x] **Step 2: Run them to see them fail**

Run: `uv run pytest apps/worker/tests/test_strumming.py -v`
Expected: ImportError, no `hold_shapes`

- [x] **Step 3: Implement `hold_shapes`**, following *One shape per chord* and *Holding it* in the spec, one private function per rule. Points the spec leaves to be read closely:

  - **Chord split.** `core` is recomputed from the chord's strums before each
    test. "Next" is the next strum of the same run; the last strum uses itself.
    With `p` the strum's pitches and `q` the next one's, a chord starts when
    `len(p & core) < 0.5 * min(len(p), len(core))`, or when both
    `(p & q) - core` and `core - (p | q)` are non-empty.
  - **Shape.** Count votes for each `(string, fret)` over all the chord's
    notes. A strum's score is the sum of votes for its recurring notes' places.
  - **Reuse.** Take an earlier chord's places only when at least one of this
    chord's strums can be held on them. Otherwise keep this chord's own, so a
    `Shape` never has an empty `strums`.
  - **Dropped chords.** Split the run into pieces at each one, then drop pieces
    with fewer than four strums. A dropped piece's notes do not change.
  - **Times.** A passage and a shape start at the first onset of their first
    strum. A shape ends where the next starts; the last ends with the passage.
  - Read every strum from the original notes, never from ones already moved.

- [x] **Step 4: Run the tests**

Run: `uv run pytest apps/worker/tests -v -k "strumming or loudness" && uv run ruff check apps/worker && make typecheck`
Expected: PASS

- [x] **Step 5: Commit**: `git add apps/worker && git commit -m "feat(014): hold one shape per chord in a strummed passage"`

---

### Task 3: Measure it, and decide

This task ends in a decision. If a condition is missed, stop after Step 8.

**Files:**
- Create: `apps/eval/src/guitarvis_eval/strumming.py`, `apps/eval/tests/test_strumming_score.py`
- Modify: `apps/eval/src/guitarvis_eval/runner.py`, `apps/eval/src/guitarvis_eval/__main__.py` (`_print_table`)
- Modify: `apps/eval/tests/test_oracle.py:89-100` (the exact summary gains a key), `apps/eval/tests/test_full.py`
- Modify: `eval/results/README.md`, `.claude/skills/eval-harness/SKILL.md` (the metrics lists)
- Create: two results files, by running the evaluation

**Interfaces:**
- Consumes: `hold_shapes`, `StrummingResult`, `onset_groups`; `Tally`, `label_at`, `NO_CHORD` from `metrics.py`.
- Produces:

```python
@dataclass(frozen=True)
class StrummingScore:          # every field defaults to zero; __add__ adds each
    held: Tally                # string accuracy after holding
    repeated: int              # pitches repeated by neighbouring groups
    switches_before: int       # ...that change string, in the mapper's notes
    switches_after: int        # ...and after holding
    strums: int                # listed strums with any true note to compare
    own_f1: float              # summed over those strums
    drawn_f1: float
    changes: Tally             # correct: caught
    strummed_sec: float
    total_sec: float

def score_strumming(
    excerpt: Excerpt, placed: Sequence[TabNote], result: StrummingResult, held: Tally
) -> StrummingScore
```

  `ExcerptScore` gains `strumming: StrummingScore | None = None`. Each group in
  the summary gains `"strumming"`:
  `{"held_string": <tally>, "switches": {"before", "after", "repeated"}, "drawn_pitch": {"strums", "own_f1", "drawn_f1"}, "chord_changes": <tally>, "strummed": {"seconds", "total", "share"}}`.
  The two F1 values there are means, and `None` with no strums.

- [x] **Step 1: Write the failing tests** in `test_strumming_score.py`. Copy `pick`, `strum`, `strums`, the chord constants and `DRIFTED` from the worker's tests. Build `Excerpt`s directly, with each `TruthNote` taken from a `TabNote`.

```python
def score(notes, chords, *, truth=None, duration=10.0) -> StrummingScore:
    true = [TruthNote(n.onset, n.duration, n.midi, n.string) for n in truth or notes]
    excerpt = Excerpt("05_x_comp", "05", "comp", duration, true, chords)
    return score_strumming(excerpt, notes, hold_shapes(notes, 6), Tally(1, 2))


def test_two_held_chords() -> None:
    s = score(
        strums(0, *[G] * 4, *[EM] * 4),
        [TruthChord(0, 2, "G:maj"), TruthChord(2, 4, "E:min")],
    )
    assert s.held == Tally(1, 2)  # passed through
    assert (s.repeated, s.switches_before, s.switches_after) == (36, 0, 0)
    assert (s.strums, s.own_f1, s.drawn_f1) == (8, 8.0, 8.0)
    assert s.changes == Tally(1, 1)
    assert s.strummed_sec == pytest.approx(3.925)
    assert s.total_sec == 10.0


def test_switches_fall_when_a_drifting_strum_is_held() -> None:
    s = score(
        [*strums(0, AM, AM), *DRIFTED, *strum(1.5, AM)], [TruthChord(0, 2, "A:min")]
    )
    assert (s.repeated, s.switches_before, s.switches_after) == (13, 4, 0)


def test_a_chord_change_the_rule_misses_is_counted() -> None:
    # The notes never change, but the label does.
    s = score(
        strums(0, G, G, G, G), [TruthChord(0, 1, "G:maj"), TruthChord(1, 2, "E:min")]
    )
    assert s.changes == Tally(0, 1)


def test_the_drawn_shape_is_scored_against_what_was_played() -> None:
    notes = strums(0, G, G, G, G)
    s = score(notes, [], truth=[n for n in notes if n.string != 5])  # no high G
    assert s.strums == 4
    assert s.drawn_f1 == pytest.approx(4 * 2 * 5 / 11)


def test_scores_add() -> None:
    total = StrummingScore(repeated=3, own_f1=0.5) + StrummingScore(
        repeated=4, own_f1=1.0
    )
    assert (total.repeated, total.own_f1) == (7, 1.5)
```

  In `test_oracle.py`, the empty excerpt's expected totals gain a `"strumming"`
  key with zero counts, `None` rates and `"total": 10.0`. In `test_full.py`, add
  `test_score_full_scores_strumming`: four G strums through stub stages give
  `score.strumming.held == Tally(24, 24)`.

- [x] **Step 2: Run them to see them fail**

Run: `uv run pytest apps/eval/tests -v`
Expected: ImportError, no `guitarvis_eval.strumming`

- [x] **Step 3: Implement the metrics**, as *How it is judged* defines them:
  - **Switches.** Group the mapper's notes once and read both sides by index.
    Compare labels at each group's first onset. Two groups with no chord have
    the same label, so they count.
  - **Drawn pitches.** F1 is over sets of pitches. True notes are those with
    onset in `[strum − 0.05, strum + 0.1]`. A strum with none is skipped. The
    shape's pitches come from `pitch_of` on `frets`.
  - **Chord changes.** Read labels 30 ms after a strum's onset
    (`LABEL_LEAD_SEC = 0.03`), since a strum can start just before its
    annotation. A pair with `NO_CHORD` on either side does not count. It is
    caught when the two strums belong to different shapes.

  In `runner.py`, both scorers call `hold_shapes(placed, len(STANDARD_TUNING))`.
  Oracle mode's held tally is `oracle_string_tally` on the held notes. Full
  mode's uses the `pairs` already matched, since holding changes no onset, pitch
  or index. The existing `string` number still scores the mapper's own notes.

- [x] **Step 4: Print five rows per group** in `_print_table`: held string accuracy, voicing switches as `before → after of repeated`, drawn-pitch F1 as `own → drawn`, chord changes caught, and time marked strummed.

- [x] **Step 5: Run the tests and document the metrics**

Run: `uv run pytest apps/eval/tests -v && make lint typecheck`
Expected: PASS. Then add each metric, in a line, to the two documents above.

- [x] **Step 6: Commit**: `git add apps/eval eval/results/README.md .claude/skills/eval-harness && git commit -m "feat(014): measure held shapes against GuitarSet"`

- [x] **Step 7: Check dev, then run the held-out player once**

  The results file must not say `dirty`, and untracked files count. The two
  `web/tsconfig*.tsbuildinfo` files are build output: add
  `web/*.tsbuildinfo` to `.git/info/exclude`, then check `git status --short`
  prints nothing.

```bash
make eval ARGS="--split dev --out /tmp/014-dev"   # comp switches near 135 → 88
make eval
make eval ARGS=--full                             # minutes; needs eval-full and --audio
```

  A dev result far from the spec's table means the code differs from the
  prototype. Find out why **before** running the held-out player.

- [x] **Step 8: Judge it.** Write `docs/specs/014-strumming/results.md` with this table filled in for both modes, and links to the two results files:

| Condition (held-out player) | Exact | Transcribed |
|---|---|---|
| Comp voicing switches fall | | |
| Comp string accuracy at most 0.5 points lower | | |
| Solo string accuracy at most 0.5 points lower | | |
| Comp drawn-pitch F1 at most 0.08 below the strums' own | | |
| At least 70% of comp chord changes caught | | |
| At most 2% of solo time marked strummed | | |

  Commit it with the results files:
  `git add eval/results docs/specs/014-strumming && git commit -m "docs(014): held-out results"`.
  **If any condition is missed, stop and take the table to the project owner.**
  Do not adjust a value and run the held-out player again.

---

### Task 4: Strummed passages in the document

**Files:**
- Modify: `packages/core/src/guitarvis_core/tabdoc.py`, `packages/core/tests/fixtures/minimal.tabdoc.json` (add `"strummed": []`)
- Modify: `apps/worker/src/guitarvis_worker/pipeline.py:181-250`
- Modify: `.claude/skills/tab-document/SKILL.md` (eight `$defs` become eleven, twice; `strummed` joins the omittable tracks)
- Generated: `schema/`, `web/src/types/`
- Test: `packages/core/tests/test_tabdoc.py`, `apps/worker/tests/test_pipeline.py`

**Interfaces:**
- Consumes: `hold_shapes` and its dataclasses.
- Produces, in `tabdoc.py`, all `Strict`:

```python
class Strum(Strict):            t: float (ge 0); note_ids: list[str] (min 1)
class Shape(Strict):            t, dur: float (ge 0); frets: list[int (ge 0) | None]; strums: list[Strum]
class StrummedPassage(Strict):  t, dur: float (ge 0); shapes: list[Shape]
TabDocument.strummed: list[StrummedPassage] = []
```

  `frets` has the description `One per string, lowest first. null is not
  played.` `strummed` has `Passages to read as strums. Everything else is picked.`

- [x] **Step 1: Write the failing tests**

```python
# test_tabdoc.py
def test_a_strummed_passage_round_trips() -> None:
    raw = load_fixture()
    raw["strummed"] = [
        {
            "t": 0.0,
            "dur": 2.0,
            "shapes": [
                {
                    "t": 0.0,
                    "dur": 2.0,
                    "frets": [0, 2, 2, 0, 0, None],
                    "strums": [{"t": 0.0, "note_ids": ["n_0000", "n_0001"]}],
                }
            ],
        }
    ]
    assert json.loads(TabDocument.model_validate(raw).model_dump_json()) == raw


def test_a_document_without_strummed_still_reads() -> None:
    raw = load_fixture()
    del raw["strummed"]
    assert TabDocument.model_validate(raw).strummed == []


# test_pipeline.py
def test_strums_reach_the_document(tmp_path: Path) -> None:
    doc = run(tmp_path, mapper=StubMapper(strums(0, G, G, G, G)))

    [passage] = doc.strummed
    [shape] = passage.shapes
    assert shape.frets == [3, 2, 0, 0, 0, 3]
    assert [s.note_ids for s in shape.strums][1] == [f"n_{i:04d}" for i in range(6, 12)]
    assert {i for s in shape.strums for i in s.note_ids} == {n.id for n in doc.notes}


def test_the_document_carries_the_held_fingering(tmp_path: Path) -> None:
    notes = [*strums(0, AM, AM), *DRIFTED, *strum(1.5, AM)]
    doc = run(tmp_path, mapper=StubMapper(notes))
    assert [(n.string, n.fret) for n in doc.notes[10:14]] == [
        (2, 2),
        (3, 2),
        (4, 1),
        (5, 0),
    ]


def test_a_crash_while_finding_strums_costs_only_the_strums(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("no strums today")

    monkeypatch.setattr("guitarvis_worker.pipeline.hold_shapes", broken)
    before = strums(0, G, G, G, G)
    doc = run(
        tmp_path,
        transcriber=StubTranscriber([NoteEvent(0.0, 0.4, 43, 0.9)]),
        mapper=StubMapper(before),
    )

    assert doc.strummed == []
    assert [(n.string, n.fret) for n in doc.notes] == [
        (n.string, n.fret) for n in before
    ]
    assert doc.warnings == []
    assert "strum" in caplog.text
```

  Move `DRIFTED` into `strum_fixture.py`, so both test files import it.

- [x] **Step 2: Run them to see them fail**

Run: `uv run pytest packages/core/tests/test_tabdoc.py apps/worker/tests/test_pipeline.py -v`
Expected: FAIL, `strummed` is an unknown field

- [x] **Step 3: Add the models**, then run `make schema`.

- [x] **Step 4: Call the helper in `run_pipeline`**, after the mapper and before loudness, only when there are notes. Inside one `try`, call `hold_shapes(tab_notes, len(tuning))` and convert its passages to the document's models; set `tab_notes` and the document's list only if both succeed. `except Exception` logs a warning with `exc_info=True` and adds nothing to `warnings`. Note ids now come from one function, `_note_id(index: int) -> str`, used here and where `Note`s are built. The comment above it says why this is not a stage, as loudness's does.

- [x] **Step 5: Run everything Python, and the web contract**

Run: `uv run pytest packages/core apps/worker && npm --prefix web test`
Expected: PASS

- [x] **Step 6: Commit**, then check the generated files are in step: `git add packages apps/worker schema web/src/types .claude/skills/tab-document && git commit -m "feat(014): strummed passages in the tab document"`, then `make schema-check`. Expected: no diff.

---

### Task 5: Read strums into the song

**Files:**
- Create: `web/src/strums.ts`, `web/src/strums.test.ts`
- Modify: `web/src/song.ts`, `web/src/song.test.ts`

**Interfaces:**
- Consumes: the generated `StrummedPassage`; `Passage`, `isHidden` from `confidence.ts`.
- Produces:

```ts
export type TabMode = "strums" | "notes";
export const RESTATE_SEC = 2;

export interface DrawnStrum {
  t: number;
  /** When it stops sounding: its longest note's end, or the next drawn strum. */
  end: number;
  places: readonly { string: number; fret: number }[];
  /** Fret numbers, rather than slashes. */
  numbers: boolean;
  /** The highest confidence among its notes that sit on the shape. */
  confidence: number;
}
export interface PlayingSpan { t: number; dur: number; label: "strummed" | "picked" }
export interface Strums {
  drawn: readonly DrawnStrum[];
  /** Notes that a strum stands for, drawn or hidden. */
  noteIds: ReadonlySet<string>;
  playing: readonly PlayingSpan[];
}
export function readStrums(
  passages: readonly StrummedPassage[], notes: readonly Note[],
  hidden: readonly Passage[], strings: number,
): Strums
```

  `Song` gains `strums: Strums`. `notes` is sorted by onset, as `buildSong` has it.

- [x] **Step 1: Write the failing tests** in `strums.test.ts`

```ts
const FRETS = [3, 2, 0, 0, 0, 3];
const OPEN = [40, 45, 50, 55, 59, 64];

/** G strums at `times`, as notes and one passage holding one shape. */
function strummed(times: number[], confidence = 0.95) {
  const notes: Note[] = times.flatMap((t, i) =>
    FRETS.map((fret, string) => ({
      id: `s${i}-${string}`, t: t + string * 0.005, dur: 0.4, midi: OPEN[string] + fret, string, fret, confidence,
    })),
  );
  const strums = times.map((t, i) => ({ t, note_ids: FRETS.map((_, s) => `s${i}-${s}`) }));
  const t = times[0];
  const dur = times[times.length - 1] + 0.425 - t;
  return { notes, passages: [{ t, dur, shapes: [{ t, dur, frets: FRETS, strums }] }] };
}
const picked = (id: string, t: number): Note => ({ id, t, dur: 0.2, midi: 64, string: 5, fret: 0, confidence: 0.95 });

it("shows numbers on a shape's first strum, and again after two seconds", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5, 3, 3.5]);
  const { drawn } = readStrums(passages, notes, [], 6);
  expect(drawn.map((s) => s.numbers)).toEqual([true, false, false, false, true, false]);
  expect(drawn[0].places).toEqual(FRETS.map((fret, string) => ({ string, fret })));
});

it("ends a strum at the next one, or with its longest note", () => {
  const { notes, passages } = strummed([1, 1.2, 1.4, 1.6]);
  const ends = readStrums(passages, notes, [], 6).drawn.map((s) => s.end);
  expect(ends.slice(0, 3)).toEqual([1.2, 1.4, 1.6]);
  expect(ends[3]).toBeCloseTo(2.025);
});

it("hides a strum only when all its notes are hidden, and restates the shape after it", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  // Covers all of the strum at 1.5, and the strum at 2 but for its top string.
  const { drawn, noteIds } = readStrums(passages, notes, [{ from: 1.4, to: 2.022 }], 6);
  expect(drawn.map((s) => [s.t, s.numbers])).toEqual([[1, true], [2, true], [2.5, false]]);
  expect(noteIds.has("s1-0")).toBe(true); // hidden, and not drawn as a note either
});

it("takes its strength from the notes on the shape", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5], 0.55);
  notes[0] = { ...notes[0], string: 1, fret: 9, confidence: 1 }; // off the shape
  expect(readStrums(passages, notes, [], 6).drawn[0].confidence).toBe(0.55);
});

it("labels strummed and picked stretches in one song", () => {
  const a = strummed([1, 1.5, 2, 2.5]);
  const notes = [picked("p0", 0.2), ...a.notes, picked("p1", 4), picked("p2", 5)];
  const spans = readStrums(a.passages, notes, [], 6).playing;
  expect(spans.map((s) => s.label)).toEqual(["picked", "strummed", "picked"]);
  expect(spans.map((s) => s.t)).toEqual([0.2, 1, 4]);
  expect(spans[0].t + spans[0].dur).toBeCloseTo(1);
  expect(spans[2].t + spans[2].dur).toBeCloseTo(5.2);
});

it("is empty for a song with nothing strummed", () => {
  const strums = readStrums([], [picked("p", 1)], [], 6);
  expect([strums.drawn, strums.noteIds.size, strums.playing]).toEqual([[], 0, []]);
});

it("ignores a string the tuning lacks, and leaves a strum it cannot read as notes", () => {
  const { notes, passages } = strummed([1, 1.5, 2, 2.5]);
  passages[0].shapes[0].strums[3].note_ids = ["gone"];
  const strums = readStrums(passages, notes, [], 4);
  expect(strums.drawn[0].places.map((p) => p.string)).toEqual([0, 1, 2, 3]);
  expect(strums.drawn).toHaveLength(3);
  expect(strums.noteIds.has("s3-0")).toBe(false);
});
```

  In `song.test.ts`, the omitted-tracks test also expects `song.strums.drawn`
  and `song.strums.playing` to equal `[]`.

- [x] **Step 2: Run them to see them fail**

Run: `npm --prefix web test`
Expected: FAIL, cannot find `./strums`

- [x] **Step 3: Implement `readStrums`**, and call it in `buildSong` with `doc.strummed ?? []`. A strum is readable when at least one of its ids is a note and one of those notes sits on the shape. A picked span runs from the first note onset in a stretch outside every strummed passage, to the next passage's start, or to the last note end after the final passage. A stretch with no onset in it has no span.

- [x] **Step 4: Run the tests**

Run: `npm --prefix web test`
Expected: PASS

- [x] **Step 5: Commit**: `git add web/src && git commit -m "feat(014): read strummed passages into the song"`

---

### Task 6: Draw strums in the tab

**Files:**
- Modify: `web/src/tab/layout.ts`
- Test: `web/src/tab/layout.test.ts`

**Interfaces:**
- Consumes: `Song.strums`, `TabMode`.
- Produces: `layout(song, now, viewport, loop, mode: TabMode = "strums"): DrawOp[]`.
  `Rows` gains `playingY: number | null`, the row between sections and chords,
  null when `song.strums.playing` is empty.

- [x] **Step 1: Write the failing tests.** Move Task 5's `strummed` helper to `web/src/test/strummed.ts` and import it in both test files.

```ts
describe("strummed passages", () => {
  const a = strummed([1, 1.5, 2, 2.5]);
  const bass = note(2.75, { string: 0, fret: 7 });
  const song = buildSong(doc({ notes: [...a.notes, bass], strummed: a.passages }));
  const slashes = (ops: DrawOp[]) =>
    ops.filter((op): op is Line => op.kind === "line" && op.x1 !== op.x2 && op.y1 !== op.y2);

  it("draws the shape once, then a slash on each of its strings", () => {
    const ops = layout(song, 0, VIEW, NO_LOOP);
    expect(frets(ops).map((op) => op.text).sort()).toEqual(["0", "0", "0", "2", "3", "3", "7"]);
    expect(slashes(ops)).toHaveLength(3 * 6);
    const middle = slashes(ops).map((op) => Math.round((op.x1 + op.x2) / 2));
    expect(new Set(middle)).toEqual(new Set([1.5, 2, 2.5].map((t) => PLAYHEAD_X + t * PX_PER_SEC)));
  });

  it("draws every note, and no slash, in notes mode", () => {
    const ops = layout(song, 0, VIEW, NO_LOOP, "notes");
    expect(frets(ops)).toHaveLength(4 * 6 + 1);
    expect(slashes(ops)).toEqual([]);
  });

  it("accents the strum that sounds, and dims the ones before it", () => {
    const ops = slashes(layout(song, 2.1, VIEW, NO_LOOP));
    expect(ops.filter((op) => op.paint === "accent")).toHaveLength(6);
    expect(ops[0].alpha).toBeLessThan(1);
  });

  it("labels the stretches in both modes", () => {
    for (const mode of ["strums", "notes"] as const) {
      const words = texts(layout(song, 0, VIEW, NO_LOOP, mode)).map((op) => op.text);
      expect(words).toContain("strummed");
    }
  });

  it("has no label row when nothing is strummed", () => {
    const plain = buildSong(doc({ notes: [note(1)] }));
    expect(rowsOf(plain).playingY).toBeNull();
    expect(rowsOf(song).height).toBeGreaterThan(rowsOf(plain).height);
  });
});
```

- [x] **Step 2: Run them to see them fail**

Run: `npm --prefix web test`
Expected: FAIL, `playingY` is undefined and no slashes are drawn

- [x] **Step 3: Implement it.**
  - In `"strums"` mode, the note loop skips ids in `song.strums.noteIds`. The
    strums in view come from `inWindow`, whose starts and ends both rise.
  - Numbers look like today's fret numbers: the same fonts, paints and knockout.
    A slash is one `line` centred on the strum's `t` and the string's `y`, rising
    to the right, width 2, in `text`, or `accent` while it sounds. Strums have no
    sustain line.
  - Opacity is `emphasis(confidence)`, times `PAST_ALPHA` once `end` has passed.
  - Labels use font `label`, paint `muted` and `labelX`, as section labels do. A
    span narrower than its label is not labelled.

- [x] **Step 4: Run the tests**

Run: `npm --prefix web test`
Expected: PASS, with every existing layout and `views.test.ts` case unedited

- [x] **Step 5: Commit**: `git add web/src && git commit -m "feat(014): draw strums in the tab"`

---

### Task 7: The Strums / All notes switch

**Files:**
- Create: `web/src/player/StrumSwitch.tsx`, `web/src/player/StrumSwitch.test.tsx`
- Modify: `web/src/player/Header.tsx`, `web/src/player/Player.tsx`, `web/src/tab/TabStrip.tsx`, `web/src/styles.css:300-346`
- Test: `web/src/player/Header.test.tsx`, `web/src/player/Player.test.tsx`

**Interfaces:**
- Consumes: `TabMode`, `layout`'s `mode`, `Song.strums.playing`.
- Produces: `TAB_MODE_KEY = "guitarvis.tab-mode"`, `useStoredTabMode(): [TabMode, (mode: TabMode) => void]`,
  `StrumSwitch({ mode, onChange })`. `Header` gains required props `mode` and
  `onMode`. `TabStrip` gains a required prop `mode`.

- [x] **Step 1: Write the failing tests.** `StrumSwitch.test.tsx` mirrors `ViewSwitch.test.tsx` case for case: it opens on Strums, remembers the choice, survives storage that throws, ignores a stored value it does not know, names its group `Tab style`, and keeps a mouse click from taking focus. Then:

```tsx
// Player.test.tsx
const G_STRUMS = strummed([1, 1.5, 2, 2.5]);

it("offers no strum switch for a song with nothing strummed", () => {
  mount();
  expect(screen.queryByRole("group", { name: "Tab style" })).toBeNull();
});

it("repaints the paused tab when the switch is clicked", async () => {
  const drawn = vi.spyOn(tabLayout, "layout"); // import * as tabLayout from "../tab/layout"
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
    () => ({ setTransform() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {}, fillText() {} }) as never,
  );
  const media = mount({ notes: G_STRUMS.notes, strummed: G_STRUMS.passages });
  await waitFor(() => expect(drawn.mock.lastCall?.[4]).toBe("strums"));

  fireEvent.click(screen.getByRole("button", { name: "All notes" }));

  await waitFor(() => expect(drawn.mock.lastCall?.[4]).toBe("notes"));
  expect(media.paused).toBe(true);
});
```

  If vitest cannot spy on the module's export, mock it with
  `vi.mock("../tab/layout", { spy: true })`; the assertions stay. Choose "Tab
  only" in storage first if the stub context upsets the guitar. Existing
  `Header.test.tsx` renders gain `mode="strums" onMode={() => {}}`.

- [x] **Step 2: Run them to see them fail**

Run: `npm --prefix web test`
Expected: FAIL, cannot find `./StrumSwitch`

- [x] **Step 3: Build it.** `StrumSwitch` follows `ViewSwitch`: the same `segmented` group, `Button`s and storage handling, with `Strums` then `All notes`. `Player` owns the mode beside the view, so a change never rebuilds the engine. `Header` shows the switch only when `song.strums.playing.length > 0`. `TabStrip` passes the mode to `layout` and lists it in its effect's dependencies; subscribing again asks the engine for a frame, which is the repaint.

- [x] **Step 4: Lay out the header.** It is a three-column grid: title, view switch, back link. Wrap both switches in one `div.switches` (flex, 8 px gap, wrapping) that takes the view switch's cell. Point the `max-width: 899px` rule at `.switches` in place of `.segmented`.

- [x] **Step 5: Run the tests**

Run: `make lint typecheck && npm --prefix web test`
Expected: PASS

- [x] **Step 6: Commit**: `git add web/src && git commit -m "feat(014): switch between strums and all notes"`

---

### Task 8: A real song, and the pull request

**Files:**
- Create: `docs/specs/014-strumming/acceptance.md`
- Modify: `CLAUDE.md` (*Things that will bite you*), `docs/specs/014-strumming/spec.md` (status), this plan's checkboxes

- [x] **Step 1: Add one bullet to `CLAUDE.md`**: strummed passages come from `guitarvis_worker/strumming.py`, after stage 4 and not as a stage; its values are from spec 014 and are not tuned by eye; finished jobs keep their old documents until re-uploaded after their job row is deleted.

- [x] **Step 2: Write `acceptance.md`, blank**, with 011's setup section and these checks:
  - [ ] The shapes follow the chord changes.
  - [ ] Each change between strummed and picked is marked within about a bar.
  - [ ] No picked line is drawn as slashes.
  - [ ] "All notes" shows every note, and the choice survives a reload.
  - [ ] On the guitar, a held chord stays on its strings.
  - [ ] The header and the label row read well in light and dark, and at 400 px wide.
  - [ ] A song finished before this change looks as it did.

- [ ] **Step 3: Run the full check with services up**

Run: `make services && make migrate && make check`
Expected: PASS, with no service tests skipped

- [ ] **Step 4: Run a song with both kinds of playing** through `make api`, `make worker` and `make web`. `tmp/nutshellandsolo.mp3` looks right by its name; ask the project owner if it is not. Look at the page and fix what is plainly broken. **The project owner fills in `acceptance.md`**, because its checks are by ear.

- [ ] **Step 5: Commit, and ask before pushing.** Set the spec's status to `Implemented` once acceptance passes. With the owner's go-ahead, push and open the PR from `.github/pull_request_template.md`. Say `Part of #53`, not `Closes`: stroke direction and the issue's later items stay open. Mention #25, with the switch counts from `results.md`.
