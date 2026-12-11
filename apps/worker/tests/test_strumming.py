"""Finding strummed passages in placed notes."""

import random
from dataclasses import replace

import pytest
from guitarvis_core.contracts import TabNote
from guitarvis_core.fretboard import pitch_of
from guitarvis_core.tabdoc import STANDARD_TUNING
from guitarvis_worker.onsets import onset_groups
from guitarvis_worker.stages.fretboard import FINGERS_BEYOND_BARRE, MapperCosts
from guitarvis_worker.strumming import (
    MAX_FINGERS_BEYOND_BARRE,
    MAX_SPAN,
    StrummingResult,
    hold_shapes,
    strum_runs,
)
from strum_fixture import AM, DRIFTED, EM, C, D, G, pick, strum, strums


def runs(notes: list[TabNote]) -> list[list[int]]:
    return strum_runs(notes, onset_groups(notes))


def test_four_strums_make_a_run_and_three_do_not() -> None:
    assert runs(strums(0, G, G, G, G)) == [[0, 1, 2, 3]]
    assert runs(strums(0, G, G, G)) == []


def test_an_arpeggio_is_not_strummed() -> None:
    assert runs([pick(0.2 * i, i % 6, 0) for i in range(24)]) == []


def test_three_notes_on_two_strings_are_not_a_strum() -> None:
    group = [(0, 3), (0, 5), (1, 2)]
    assert runs([pick(0.5 * i, s, f) for i in range(4) for s, f in group]) == []


def test_a_run_breaks_at_a_gap_over_two_seconds() -> None:
    first = strums(0, G, G, G, G)  # the last strum starts at 1.5
    assert len(runs(first + strums(3.5, G, G, G, G))) == 1
    assert len(runs(first + strums(3.6, G, G, G, G))) == 2


def test_one_group_between_strums_is_allowed_and_two_are_not() -> None:
    first, second = strums(0, G, G, G, G), strums(2, G, G, G, G)
    assert runs([*first, pick(1.75, 0, 3), *second]) == [[0, 1, 2, 3, 5, 6, 7, 8]]
    assert len(runs([*first, pick(1.7, 0, 3), pick(1.8, 1, 2), *second])) == 2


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


def test_moves_in_one_strum_are_decided_together() -> None:
    chord = "x02250"  # E4 on both the B and the high E string
    # Both E4s are elsewhere, one sharing the D string until it moves.
    stray = [pick(1.0, 1, 0), pick(1.0, 2, 2), pick(1.01, 3, 9), pick(1.02, 2, 14)]
    result = hold_shapes([*strums(0, chord, chord), *stray, *strum(1.5, chord)], 6)

    moved = [(n.string, n.fret) for n in result.notes[10:14]]
    assert moved == [(1, 0), (2, 2), (4, 5), (5, 0)]
    assert len(result.passages[0].shapes[0].strums) == 4


def test_an_earlier_shape_no_strum_can_take_is_not_reused() -> None:
    low = [(1, 3), (2, 2), (3, 0), (4, 1)]
    high = [(0, 8), (1, 7), (2, 5), (3, 5)]  # the same four pitches
    notes = [
        *[pick(0.5 * i, s, f) for i in range(2) for s, f in low],
        *strums(1, D, D),
        # A different stray each time holds the B string, where C4 would go.
        *[pick(2 + 0.5 * i, s, f) for i in range(4) for s, f in [*high, (4, 6 + i)]],
    ]
    assert shown(notes) == [[frets("x3201x"), frets(D), frets("8755xx")]]
    assert hold_shapes(notes, 6).notes == notes


@pytest.mark.parametrize(("after", "starts"), [(4, [0.0, 3.0]), (3, [0.0])])
def test_a_chord_without_a_shape_splits_the_passage(
    after: int, starts: list[float]
) -> None:
    # Two notes on the D string in every strum, so none can give the shape.
    mixed = [n for t in (2.0, 2.5) for n in [*strum(t, D), pick(t + 0.03, 2, 12)]]
    last = strums(3, *[G] * after)
    last[-1] = pick(last[-1].onset, 4, 8)  # G4 a string lower
    notes = [*strums(0, G, G, G, G), *mixed, *last]
    result = hold_shapes(notes, 6)

    assert [p.onset for p in result.passages] == pytest.approx(starts)
    assert result.passages[0].duration == pytest.approx(1.925)
    # Only a piece with four strums is held, so only there does G4 move back.
    assert (result.notes == notes) == (after < 4)


def test_strum_notes_index_the_callers_order_and_include_strays() -> None:
    notes = strums(0, D, D, D, D)
    stray = pick(0.53, 0, 5)  # A2 in the second strum, outside D's shape
    notes.append(stray)
    random.Random(7).shuffle(notes)
    result = hold_shapes(notes, 6)

    [passage] = result.passages
    [shape] = passage.shapes
    assert shape.frets == frets("xx0232")
    held = [[result.notes[i] for i in s.notes] for s in shape.strums]
    assert [{n.midi for n in strum} for strum in held] == [
        {50, 57, 62, 66},
        {45, 50, 57, 62, 66},
        {50, 57, 62, 66},
        {50, 57, 62, 66},
    ]
    assert {i for s in shape.strums for i in s.notes} == set(range(len(notes)))
    assert stray in [result.notes[i] for i in shape.strums[1].notes]


def test_a_shape_lasts_until_the_next_one_starts() -> None:
    notes = strums(0, G, G, G, G, EM, EM, EM, EM)
    [passage] = hold_shapes(notes, 6).passages
    first, second = passage.shapes

    assert (first.onset, first.duration) == (0.0, pytest.approx(2.0))
    assert (second.onset, second.duration) == (2.0, pytest.approx(1.925))
    assert second.onset + second.duration == pytest.approx(
        passage.onset + passage.duration
    )


def test_a_shape_spans_its_chord_though_the_edge_strums_are_not_held() -> None:
    def odd(t: float) -> list[TabNote]:
        # A3 belongs on the G string, but a stray E4 holds that string.
        return [pick(t, 1, 0), pick(t, 2, 7), pick(t, 3, 9), pick(t, 5, 0)]

    notes = [*strums(0, G, G), *odd(1.0), *strums(1.5, AM, AM, AM), *odd(3.0)]
    result = hold_shapes(notes, 6)

    [passage] = result.passages
    first, second = passage.shapes
    assert result.notes[12:16] == odd(1.0)
    assert result.notes[-4:] == odd(3.0)
    assert [s.onset for s in second.strums] == pytest.approx([1.505, 2.005, 2.505])
    assert (first.onset, first.duration) == (0.0, pytest.approx(1.0))
    assert (second.onset, second.duration) == (1.0, pytest.approx(2.4))
    assert passage.duration == pytest.approx(3.4)


def test_a_strum_with_no_note_on_the_shape_is_left_out() -> None:
    def at(t: float, *places: tuple[int, int]) -> list[TabNote]:
        return [pick(t, s, f) for s, f in places]

    abc = [(1, 0), (2, 2), (3, 2)]  # A2, E3, A3: the shape
    elsewhere = [(0, 5), (1, 7), (2, 7)]  # the same pitches, off the shape
    de = [(4, 1), (5, 0)]  # C4 and E4, in the core but not the shape
    stranger = [(3, 5), (4, 5), (0, 0)]  # C4, E4 and E2
    notes = [
        *at(0.0, *abc),
        *at(0.5, *elsewhere, *de),
        *at(1.0, *elsewhere, *de),
        *at(1.5, *abc),
        *at(2.0, *stranger),
        *at(2.5, *abc),
        *at(3.0, *abc),
    ]
    result = hold_shapes(notes, 6)

    [passage] = result.passages
    [shape] = passage.shapes
    assert shape.frets == frets("x022xx")
    assert [s.onset for s in shape.strums] == [0.0, 0.5, 1.0, 1.5, 2.5, 3.0]
    assert [(n.string, n.fret) for n in result.notes[3:6]] == abc
    assert result.notes[18:21] == notes[18:21]


@pytest.mark.parametrize(("ghosts", "frets_are"), [(1, "xx0232"), (2, "5x0232")])
def test_a_pitch_in_under_a_third_of_the_strums_is_not_in_the_shape(
    ghosts: int, frets_are: str
) -> None:
    notes = strums(0, D, D, D, D)
    for t in [0.0, 0.5][:ghosts]:
        notes.append(pick(t, 0, 5))  # A2, outside D
    [passage] = hold_shapes(notes, 6).passages

    [shape] = passage.shapes
    assert shape.frets == frets(frets_are)
    assert sum(len(s.notes) for s in shape.strums) == len(notes)


def test_a_chord_that_returns_puts_its_notes_on_the_first_places() -> None:
    low = [(1, 3), (2, 2), (3, 0), (4, 1)]
    high = [(0, 8), (1, 7), (2, 5), (3, 5)]  # the same four pitches
    notes = [
        *[pick(0.5 * i, s, f) for i in range(2) for s, f in low],
        *strums(1, D, D),
        *[pick(2 + 0.5 * i, s, f) for i in range(2) for s, f in high],
    ]
    result = hold_shapes(notes, 6)

    assert [(n.string, n.fret) for n in result.notes[16:]] == low * 2
    assert [n.midi for n in result.notes] == [n.midi for n in notes]
    [passage] = result.passages
    assert [s.notes for s in passage.shapes[2].strums] == [
        (16, 17, 18, 19),
        (20, 21, 22, 23),
    ]


@pytest.mark.parametrize(
    ("chord", "odd"),
    [
        # Moved to the nut, the chord is 8 frets from the melody note.
        (C, [(0, 8), (1, 7), (2, 5), (3, 5), (5, 10)]),
        # Moved onto the barre, the bass note needs a fifth finger.
        ("x24442", [(0, 4), (1, 9), (2, 9), (3, 8), (4, 7)]),
    ],
)
def test_a_strum_no_hand_could_play_on_the_shape_is_left_as_notes(
    chord: str, odd: list[tuple[int, int]]
) -> None:
    before, after = strums(0, chord, chord), strums(1.5, chord, chord)
    strum_notes = [pick(1.0, string, fret) for string, fret in odd]
    result = hold_shapes([*before, *strum_notes, *after], 6)

    assert result.notes[len(before) : len(before) + len(odd)] == strum_notes
    [passage] = result.passages
    assert [s.frets for s in passage.shapes] == [frets(chord)]
    assert len(passage.shapes[0].strums) == 4


def test_the_hand_is_the_mappers() -> None:
    # Copied, because the helper imports no stage.
    assert MapperCosts().max_span == MAX_SPAN
    assert FINGERS_BEYOND_BARRE == MAX_FINGERS_BEYOND_BARRE


def test_a_returning_chord_keeps_its_own_shape_when_that_holds_more_strums() -> None:
    # The same Am up the neck, under a melody on the string the first one needs.
    high = [(0, 5), (1, 7), (2, 7), (3, 5)]
    returning = [high, *([*high, (4, top)] for top in (5, 6, 7, 8, 10))]
    notes = [
        *[pick(0.0, s, f) for s, f in [(1, 0), (2, 2), (3, 2), (4, 1)]],
        *strums(0.5, "xx3211", "xx3211"),
        *[pick(1.5 + 0.5 * i, s, f) for i, c in enumerate(returning) for s, f in c],
    ]
    result = hold_shapes(notes, 6)

    last = result.passages[0].shapes[-1]
    assert (last.frets, len(last.strums)) == (frets("5775xx"), 6)
    assert result.notes == notes


def test_a_strum_with_too_few_recurring_notes_does_not_cost_the_chord_its_shape() -> (
    None
):
    thin = [[(2, 2), (3, 0), (5, stray)] for stray in (3, 5, 7, 8)]
    full = [[(1, 7), (2, 5), (3, 5)]] * 2
    notes = [pick(0.5 * i, s, f) for i, c in enumerate([*thin, *full]) for s, f in c]
    assert shown(notes) == [[frets("x755xx")]]
