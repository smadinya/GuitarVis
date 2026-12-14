"""How held shapes are scored against GuitarSet (spec 014, *How it is judged*)."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from guitarvis_core.contracts import FretboardResult, NoteEvent, TabNote
from guitarvis_eval.__main__ import _print_table
from guitarvis_eval.baseline import LowestFretMapper
from guitarvis_eval.dataset import Excerpt, TruthChord, TruthNote
from guitarvis_eval.metrics import Tally
from guitarvis_eval.runner import ExcerptScore, score_full, score_oracle, summarize
from guitarvis_eval.strumming import StrummingScore, score_strumming
from guitarvis_worker.strumming import hold_shapes

# Copied from the worker's tests, which this package cannot import.
OPEN = (40, 45, 50, 55, 59, 64)
G, D, EM, AM = "320003", "xx0232", "022000", "x02210"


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


# Am's E3 and A3 a string lower, as the mapper sometimes places them.
DRIFTED = [pick(1.0, 1, 7), pick(1.01, 2, 7), pick(1.015, 4, 1), pick(1.02, 5, 0)]


def truth_of(notes: Sequence[TabNote]) -> list[TruthNote]:
    return [TruthNote(n.onset, n.duration, n.midi, n.string) for n in notes]


def score(
    notes: list[TabNote],
    chords: list[TruthChord],
    *,
    truth: list[TabNote] | None = None,
    duration: float = 10.0,
) -> StrummingScore:
    true = truth_of(truth or notes)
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


# Voicing switches


def test_a_smaller_group_breaks_the_pair() -> None:
    am = TruthChord(0, 2, "A:min")
    between = [pick(0.75, 1, 0), pick(0.75, 2, 2)]  # two notes, both in the chord
    s = score([*strums(0, AM, AM), *between, *DRIFTED, *strum(1.5, AM)], [am])
    # Only the first two strums and the last two are neighbours.
    assert (s.repeated, s.switches_before, s.switches_after) == (9, 2, 0)


def test_a_group_of_three_notes_is_enough_for_a_pair() -> None:
    # Not a strum, so nothing is held: three notes on two strings, then A2
    # moves from the A string to the low one.
    first = [pick(0, 0, 3), pick(0, 1, 0), pick(0, 1, 12)]
    second = [pick(0.5, 0, 3), pick(0.5, 0, 5), pick(0.5, 1, 12)]
    s = score([*first, *second], [])
    assert (s.repeated, s.switches_before, s.switches_after) == (3, 1, 1)


def test_groups_with_different_chords_are_not_compared() -> None:
    chords = [TruthChord(0, 1, "A:min"), TruthChord(1, 2, "C:maj")]
    s = score([*strums(0.5, AM), *DRIFTED], chords)
    assert (s.repeated, s.switches_before) == (0, 0)


def test_a_group_s_chord_is_read_at_its_first_onset() -> None:
    # The second group starts 20 ms before the new chord's annotation, so it is
    # still under the first. Only a chord change reads its label later.
    chords = [TruthChord(0, 0.52, "A:min"), TruthChord(0.52, 2, "C:maj")]
    first = [pick(0, 0, 3), pick(0, 1, 0), pick(0, 1, 12)]
    second = [pick(0.5, 0, 3), pick(0.5, 0, 5), pick(0.53, 1, 12)]
    s = score([*first, *second], chords)
    assert (s.repeated, s.switches_before, s.switches_after) == (3, 1, 1)


def test_groups_with_no_chord_are_compared() -> None:
    s = score([*strums(0.5, AM), *DRIFTED], [])
    assert (s.repeated, s.switches_before) == (4, 2)


def test_a_pitch_gaining_or_losing_a_second_string_has_not_moved() -> None:
    # E4 on the B and high E strings, then on one, then on the B and G strings.
    both, one = [(1, 0), (2, 2), (4, 5), (5, 0)], [(1, 0), (2, 2), (5, 0)]
    moved = [(1, 0), (2, 2), (3, 9), (4, 5)]
    played = [both, one, both, moved]
    s = score([pick(3.0 * i, *p) for i, g in enumerate(played) for p in g], [])
    assert (s.repeated, s.switches_before) == (9, 1)


# Drawn pitches


def test_a_strum_s_own_notes_and_its_shape_are_scored_apart() -> None:
    # The last strum leaves out the high G, and the shape draws it anyway.
    s = score(strums(0, G, G, G, "32000x"), [])
    assert s.own_f1 == 4.0
    assert s.drawn_f1 == pytest.approx(3 + 2 * 5 / 11)


def test_a_strum_with_no_true_notes_is_skipped() -> None:
    notes = strums(0, G, G, G, G)
    s = score(notes, [], truth=notes[:12])  # the first two strums
    assert (s.strums, s.own_f1, s.drawn_f1) == (2, 2.0, 2.0)


@pytest.mark.parametrize(
    ("shift", "near"), [(-0.06, 0), (-0.04, 4), (0.09, 4), (0.11, 0)]
)
def test_true_notes_count_from_50ms_before_a_strum_to_100ms_after(
    shift: float, near: int
) -> None:
    # One string, so each strum has one true note at exactly `shift`.
    notes = strums(1, G, G, G, G)
    low = [replace(n, onset=n.onset + shift) for n in notes if n.string == 0]
    assert score(notes, [], truth=low).strums == near


def test_a_strum_left_out_of_the_document_is_not_scored() -> None:
    # A3 belongs on the G string, but a stray E4 holds that string.
    odd = [pick(1.0, 1, 0), pick(1.0, 2, 7), pick(1.0, 3, 9), pick(1.0, 5, 0)]
    assert score([*strums(0, AM, AM), *odd, *strums(1.5, AM, AM)], []).strums == 4


# Chord changes


@pytest.mark.parametrize(
    "chords",
    [
        [TruthChord(0, 2, "G:maj")],  # nothing annotated after
        [TruthChord(0, 2, "N"), TruthChord(2, 4, "E:min")],
    ],
)
def test_a_change_to_or_from_no_chord_is_not_a_chord_change(
    chords: list[TruthChord],
) -> None:
    assert score(strums(0, *[G] * 4, *[EM] * 4), chords).changes == Tally()


def test_a_new_shape_under_one_chord_is_not_a_chord_change() -> None:
    s = score(strums(0, *[G] * 4, *[EM] * 4), [TruthChord(0, 4, "G:maj")])
    assert s.changes == Tally()


def test_a_strum_just_before_its_annotation_has_the_new_chord() -> None:
    chords = [TruthChord(0, 2.02, "G:maj"), TruthChord(2.02, 4, "E:min")]
    assert score(strums(0, *[G] * 4, *[EM] * 4), chords).changes == Tally(1, 1)


def test_a_chord_that_returns_is_a_new_shape() -> None:
    # The third chord is drawn exactly as the first, and still starts anew.
    chords = [
        TruthChord(0, 1, "G:maj"),
        TruthChord(1, 2, "D:maj"),
        TruthChord(2, 3, "G:maj"),
    ]
    assert score(strums(0, G, G, D, D, G, G), chords).changes == Tally(2, 2)


def test_chord_changes_are_not_scored_across_passages() -> None:
    s = score(
        [*strums(0, *[G] * 4), *strums(5, *[EM] * 4)],
        [TruthChord(0, 4, "G:maj"), TruthChord(4, 8, "E:min")],
    )
    assert s.changes == Tally()
    assert s.strummed_sec == pytest.approx(1.925 + 1.925)


def test_nothing_strummed() -> None:
    s = score([pick(0.3 * i, 5, i % 5) for i in range(12)], [])
    assert s == StrummingScore(held=Tally(1, 2), total_sec=10.0)


# In the runner


class FixedMapper:
    """Places the notes as told, whatever it is given."""

    def __init__(self, placed: list[TabNote]) -> None:
        self.placed = placed

    def assign(
        self, notes: Sequence[NoteEvent], tuning: Sequence[str]
    ) -> FretboardResult:
        return FretboardResult(notes=list(self.placed), warnings=[])


def drifting_excerpt() -> tuple[Excerpt, list[TabNote]]:
    """Four Am strums, and the mapper's notes with the third one drifting."""
    placed = [*strums(0, AM, AM), *DRIFTED, *strum(1.5, AM)]
    played = [*placed[:10], *hold_shapes(placed, 6).notes[10:14], *placed[14:]]
    chords = [TruthChord(0, 2, "A:min")]
    excerpt = Excerpt("05_x_comp", "05", "comp", 10.0, truth_of(played), chords)
    return excerpt, placed


def test_oracle_mode_scores_held_notes_beside_the_mapper_s() -> None:
    excerpt, placed = drifting_excerpt()
    s = score_oracle(excerpt, FixedMapper(placed), LowestFretMapper())
    assert s.strings == Tally(17, 19)
    assert s.strumming is not None
    assert s.strumming.held == Tally(19, 19)
    assert (s.strumming.switches_before, s.strumming.switches_after) == (4, 0)


def test_full_mode_scores_held_notes_beside_the_mapper_s(tmp_path: Path) -> None:
    pytest.importorskip("mir_eval")

    class Silent:
        def transcribe(self, stem_path: Path) -> list[NoteEvent]:
            return []

    excerpt, placed = drifting_excerpt()
    s = score_full(
        excerpt,
        tmp_path / "x.wav",
        transcriber=Silent(),
        analyzer=None,
        mapper=FixedMapper(placed),
    )
    assert s.strings == Tally(17, 19)
    assert s.strumming is not None
    assert s.strumming.held == Tally(19, 19)


SCORED = StrummingScore(
    held=Tally(3, 4),
    repeated=1200,
    switches_before=135,
    switches_after=88,
    strums=4,
    own_f1=3.8,
    drawn_f1=3.6,
    changes=Tally(4, 5),
    strummed_sec=2.5,
    total_sec=10.0,
)


def test_the_summary_averages_over_strums_not_excerpts() -> None:
    summary = summarize(
        [
            ExcerptScore("a", "comp", Tally(), strumming=SCORED),
            ExcerptScore(
                "b",
                "comp",
                Tally(),
                strumming=StrummingScore(
                    strums=1, own_f1=0.7, drawn_f1=0.4, total_sec=10.0
                ),
            ),
        ]
    )
    assert summary["comp"]["strumming"] == {  # type: ignore[index]
        "held_string": {"correct": 3, "total": 4, "rate": 0.75},
        "switches": {"before": 135, "after": 88, "repeated": 1200},
        "drawn_pitch": {
            "strums": 5,
            "own_f1": pytest.approx(0.9),
            "drawn_f1": pytest.approx(0.8),
        },
        "chord_changes": {"correct": 4, "total": 5, "rate": 0.8},
        "strummed": {"seconds": 2.5, "total": 20.0, "share": 0.125},
    }


def test_the_summary_has_no_strumming_when_nothing_scored_it() -> None:
    assert "strumming" not in summarize([ExcerptScore("a", "comp", Tally())])["all"]  # type: ignore[operator]


def test_the_table_prints_five_rows(capsys: pytest.CaptureFixture[str]) -> None:
    _print_table(summarize([ExcerptScore("a", "comp", Tally(), strumming=SCORED)]))
    lines = capsys.readouterr().out.splitlines()
    assert lines[2:7] == [
        "  held string accuracy        75.0%",
        "  voicing switches           135 → 88 of 1200",
        "  drawn-pitch F1             0.950 → 0.900",
        "  chord changes caught        80.0%",
        "  time marked strummed        25.0%",
    ]


def test_the_table_prints_dashes_with_no_strums(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _print_table(
        summarize([ExcerptScore("a", "solo", Tally(), strumming=StrummingScore())])
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[4] == "  drawn-pitch F1             — → —"
