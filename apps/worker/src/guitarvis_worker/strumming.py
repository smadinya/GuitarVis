"""Where the guitar is strummed rather than picked.

Not a stage. Like `loudness.py`, it imports no stage, uses only the standard
library and is not cached, so it runs in CI without the ml extra and no
stage's cached output changes. It runs after the fretboard mapper, from the
notes the mapper placed, so any transcriber and any mapper gets it. See
spec 014, *Where it runs* to *Holding it*.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from guitarvis_core.contracts import TabNote

from guitarvis_worker.onsets import onset_groups

MIN_STRINGS = 3  # different strings a group needs to be a strum
MAX_GAP_SEC = 2.0  # between the first onsets of consecutive strums in a run
MAX_BETWEEN = 1  # other onset groups allowed between consecutive strums
MIN_STRUMS = 4  # strums a run needs to be a passage
CORE_SHARE = 1 / 2  # of a chord's strums so far, for a pitch to be in its core
MIN_SHARED = 1 / 2  # of the smaller of a strum and the core, to stay on a chord
RECURRING_SHARE = 1 / 3  # of a chord's strums, for a pitch to be in its shape
MIN_SHAPE_NOTES = 3
# What a hand can hold, as the mapper has it: the frets it spans, and the notes
# it frets above the one the index finger bars. Copied, because this imports no
# stage; a test keeps the two the same.
MAX_SPAN = 4
MAX_FINGERS_BEYOND_BARRE = 3

# The pitch at each (string, fret) a shape plays.
type _Places = Mapping[tuple[int, int], int]


@dataclass(frozen=True)
class Strum:
    """A strum held on its shape. `notes` are indices into the notes."""

    onset: float
    notes: tuple[int, ...]


@dataclass(frozen=True)
class Shape:
    """One chord's fingering, and the strums that play it.

    `frets` has one entry per string, low first. `None` is not played.
    `strums` is never empty, but leaves out a strum that could not be held.
    """

    onset: float
    duration: float
    frets: tuple[int | None, ...]
    strums: tuple[Strum, ...]


@dataclass(frozen=True)
class StrummedPassage:
    onset: float
    duration: float
    shapes: tuple[Shape, ...]


@dataclass(frozen=True)
class StrummingResult:
    """The notes, in the order given, and where they are strummed."""

    notes: list[TabNote]
    passages: list[StrummedPassage]


def hold_shapes(notes: Sequence[TabNote], string_count: int) -> StrummingResult:
    """Find the strummed passages and play each chord in them one way.

    Only a note's string and fret can change, and only to a place the mapper
    gave the same pitch, so the pitch still agrees with the tuning.
    """
    groups = onset_groups(notes)
    held = list(notes)
    passages: list[StrummedPassage] = []
    for run in strum_runs(notes, groups):
        for piece in _pieces(notes, groups, _chords(notes, groups, run)):
            passage, moved = _passage(notes, groups, piece, string_count)
            passages.append(passage)
            for index, note in moved.items():
                held[index] = note
    return StrummingResult(held, passages)


def strum_runs(
    notes: Sequence[TabNote], groups: Sequence[Sequence[int]]
) -> list[list[int]]:
    """Runs of at least `MIN_STRUMS` strums, as indices into `groups`.

    A strum is a group on at least `MIN_STRINGS` different strings. Strums
    share a run while their first onsets are at most `MAX_GAP_SEC` apart and
    at most `MAX_BETWEEN` other groups fall between them. A local rule with no
    song-wide setting, so one song can hold strummed and picked passages.
    """
    runs: list[list[int]] = []
    current: list[int] = []
    for index, group in enumerate(groups):
        if len({notes[i].string for i in group}) < MIN_STRINGS:
            continue
        if current and not _continues(notes, groups, current[-1], index):
            runs.append(current)
            current = []
        current.append(index)
    runs.append(current)
    return [run for run in runs if len(run) >= MIN_STRUMS]


def _continues(
    notes: Sequence[TabNote], groups: Sequence[Sequence[int]], before: int, after: int
) -> bool:
    gap = notes[groups[after][0]].onset - notes[groups[before][0]].onset
    return gap <= MAX_GAP_SEC and after - before - 1 <= MAX_BETWEEN


def _chords(
    notes: Sequence[TabNote], groups: Sequence[Sequence[int]], run: Sequence[int]
) -> list[list[int]]:
    """Split a run where the chord changes, as read from the pitches."""
    pitches = [{notes[i].midi for i in groups[g]} for g in run]
    chords: list[list[int]] = []
    heard: Counter[int] = Counter()  # strums of the current chord with each pitch
    for position, group in enumerate(run):
        strum = pitches[position]
        # The last strum has no next one, and is judged alone.
        following = pitches[min(position + 1, len(run) - 1)]
        if not chords or _changes(
            _in_share(heard, CORE_SHARE, len(chords[-1])), strum, following
        ):
            chords.append([])
            heard.clear()
        chords[-1].append(group)
        heard.update(strum)
    return chords


def _changes(core: set[int], strum: set[int], following: set[int]) -> bool:
    """Whether `strum` starts a new chord after one with this core.

    Counting shared notes is not enough: C and Am share most of theirs.
    Asking the next strum too keeps one stray note from starting a chord.
    """
    if len(strum & core) < MIN_SHARED * min(len(strum), len(core)):
        return True
    new_stays = (strum & following) - core
    old_goes = core - (strum | following)
    return bool(new_stays and old_goes)


def _in_share(heard: Counter[int], share: float, strums: int) -> set[int]:
    return {pitch for pitch, count in heard.items() if count >= share * strums}


def _pieces(
    notes: Sequence[TabNote],
    groups: Sequence[Sequence[int]],
    chords: Sequence[list[int]],
) -> list[list[tuple[list[int], _Places]]]:
    """Chords with their own shapes, split where a chord has none.

    A piece left with fewer than `MIN_STRUMS` strums stays picked notes.
    """
    pieces: list[list[tuple[list[int], _Places]]] = [[]]
    for chord in chords:
        places = _own_places(notes, [groups[g] for g in chord])
        if places is None:
            pieces.append([])
        else:
            pieces[-1].append((chord, places))
    return [p for p in pieces if sum(len(chord) for chord, _ in p) >= MIN_STRUMS]


def _own_places(
    notes: Sequence[TabNote], strums: Sequence[Sequence[int]]
) -> _Places | None:
    """The fingering of the strum the rest of the chord agrees with most.

    Pitches that seldom recur are set aside as likely ghosts or bleed. A strum
    with two notes on one string cannot win, as it may mix two fingerings. Nor
    can one left with too few notes for a shape, however popular they are.
    """
    heard = Counter(pitch for s in strums for pitch in {notes[i].midi for i in s})
    recurring = _in_share(heard, RECURRING_SHARE, len(strums))
    votes = Counter((notes[i].string, notes[i].fret) for s in strums for i in s)
    candidates = [
        {
            (notes[i].string, notes[i].fret): notes[i].midi
            for i in strum
            if notes[i].midi in recurring
        }
        for strum in strums
        if len({notes[i].string for i in strum}) == len(strum)
    ]
    # `max` keeps the first of equals, so the earliest strum wins a tie.
    return max(
        (places for places in candidates if len(places) >= MIN_SHAPE_NOTES),
        key=lambda places: sum(votes[p] for p in places),
        default=None,
    )


def _passage(
    notes: Sequence[TabNote],
    groups: Sequence[Sequence[int]],
    piece: Sequence[tuple[list[int], _Places]],
    string_count: int,
) -> tuple[StrummedPassage, dict[int, TabNote]]:
    """One passage, and its held strums' notes by their index in `notes`."""
    starts = [notes[groups[chord[0]][0]].onset for chord, _ in piece]
    last_chord, _ = piece[-1]
    end = _end(notes, groups, last_chord[-1])
    shapes: list[Shape] = []
    used: list[_Places] = []
    moved: dict[int, TabNote] = {}
    for (chord, own), start, stop in zip(
        piece, starts, [*starts[1:], end], strict=True
    ):
        places, strums = _hold_chord(notes, [groups[g] for g in chord], own, used)
        used.append(places)
        for strum, held in strums:
            moved.update(zip(strum, held, strict=True))
        fret_on = dict(places.keys())
        shapes.append(
            Shape(
                onset=start,
                duration=stop - start,
                frets=tuple(fret_on.get(s) for s in range(string_count)),
                strums=tuple(
                    Strum(notes[strum[0]].onset, tuple(strum)) for strum, _ in strums
                ),
            )
        )
    return StrummedPassage(starts[0], end - starts[0], tuple(shapes)), moved


def _hold_chord(
    notes: Sequence[TabNote],
    strums: Sequence[Sequence[int]],
    own: _Places,
    earlier: Sequence[_Places],
) -> tuple[_Places, list[tuple[Sequence[int], list[TabNote]]]]:
    """The places to play a chord on, and each strum that can be held there.

    An earlier shape with the same pitches comes first, so a chord that returns
    is played the same way, unless that would leave out strums that the chord's
    own shape holds. Its own shape always holds at least the strum it came from.
    """
    held = _hold_strums(notes, strums, own)
    for places in earlier:
        if set(places.values()) == set(own.values()):
            moved = _hold_strums(notes, strums, places)
            if len(moved) >= len(held):
                return places, moved
    return own, held


def _hold_strums(
    notes: Sequence[TabNote], strums: Sequence[Sequence[int]], places: _Places
) -> list[tuple[Sequence[int], list[TabNote]]]:
    moved = [(strum, _hold([notes[i] for i in strum], places)) for strum in strums]
    return [(strum, held) for strum, held in moved if held is not None]


def _hold(strum: Sequence[TabNote], places: _Places) -> list[TabNote] | None:
    """The strum's notes moved onto the shape, or None if it cannot take it.

    Notes outside the shape stay where they are, so a move can put two notes on
    one string, or ask for a chord no hand can play.
    """
    free = sorted(places.keys() - {(n.string, n.fret) for n in strum})
    held: list[TabNote] = []
    for note in strum:
        if (note.string, note.fret) not in places:
            place = next((p for p in free if places[p] == note.midi), None)
            if place is not None:
                free.remove(place)
                note = replace(note, string=place[0], fret=place[1])
        held.append(note)
    if len({n.string for n in held}) < len(held):
        return None
    if held != list(strum) and not _playable(held):
        return None
    on_shape = any((n.string, n.fret) in places for n in held)
    return held if on_shape else None


def _playable(strum: Sequence[TabNote]) -> bool:
    """Whether a hand can hold these places, by the mapper's rule."""
    fretted = [note.fret for note in strum if note.fret > 0]
    if not fretted:
        return True
    low = min(fretted)
    beyond_barre = sum(fret > low for fret in fretted)
    return max(fretted) - low <= MAX_SPAN and beyond_barre <= MAX_FINGERS_BEYOND_BARRE


def _end(notes: Sequence[TabNote], groups: Sequence[Sequence[int]], last: int) -> float:
    """When a passage ends whose last strum is group `last`.

    Never after the next onset, so a picked note is never inside a passage.
    """
    end = max(notes[i].onset + notes[i].duration for i in groups[last])
    if last + 1 < len(groups):
        end = min(end, notes[groups[last + 1][0]].onset)
    return end
