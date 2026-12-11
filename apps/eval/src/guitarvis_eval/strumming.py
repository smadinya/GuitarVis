"""What holding one shape per chord gains, and what it costs.

The numbers spec 014 is judged by, as its *How it is judged* defines them.
Like `metrics.py`, everything here counts, so excerpts add up before anything
is divided.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from guitarvis_core.contracts import TabNote
from guitarvis_core.fretboard import pitch_of
from guitarvis_core.tabdoc import STANDARD_TUNING
from guitarvis_worker.onsets import onset_groups
from guitarvis_worker.strumming import StrummedPassage, StrummingResult

from guitarvis_eval.dataset import Excerpt, TruthChord
from guitarvis_eval.metrics import NO_CHORD, Tally, label_at

MIN_VOICING_NOTES = 3  # in each of two groups, to compare their voicings
# True notes from this long before a strum to this long after it are the strum's.
TRUTH_BEFORE_SEC = 0.05
TRUTH_AFTER_SEC = 0.1
LABEL_LEAD_SEC = 0.03  # a strum can start just before its chord's annotation


@dataclass(frozen=True)
class StrummingScore:
    held: Tally = field(default_factory=Tally)  # string accuracy after holding
    repeated: int = 0  # pitches repeated by neighbouring groups
    switches_before: int = 0  # ...that change string, in the mapper's notes
    switches_after: int = 0  # ...and after holding
    strums: int = 0  # listed strums with any true note to compare
    own_f1: float = 0.0  # summed over those strums, for their own notes
    drawn_f1: float = 0.0  # ...and for the shape drawn for them
    changes: Tally = field(default_factory=Tally)  # true chord changes; correct: caught
    strummed_sec: float = 0.0
    total_sec: float = 0.0

    def __add__(self, other: "StrummingScore") -> "StrummingScore":
        return StrummingScore(
            held=self.held + other.held,
            repeated=self.repeated + other.repeated,
            switches_before=self.switches_before + other.switches_before,
            switches_after=self.switches_after + other.switches_after,
            strums=self.strums + other.strums,
            own_f1=self.own_f1 + other.own_f1,
            drawn_f1=self.drawn_f1 + other.drawn_f1,
            changes=self.changes + other.changes,
            strummed_sec=self.strummed_sec + other.strummed_sec,
            total_sec=self.total_sec + other.total_sec,
        )


def score_strumming(
    excerpt: Excerpt, placed: Sequence[TabNote], result: StrummingResult, held: Tally
) -> StrummingScore:
    """Score `result`, which came from holding `placed`.

    `held` is passed in because each mode pairs notes with the truth its own way.
    """
    repeated, before, after = _switches(excerpt.chords, placed, result.notes)
    strums, own_f1, drawn_f1 = _pitch_f1(excerpt, result)
    return StrummingScore(
        held=held,
        repeated=repeated,
        switches_before=before,
        switches_after=after,
        strums=strums,
        own_f1=own_f1,
        drawn_f1=drawn_f1,
        changes=sum(
            (_changes_caught(excerpt.chords, p) for p in result.passages), Tally()
        ),
        strummed_sec=sum(p.duration for p in result.passages),
        total_sec=excerpt.duration,
    )


def _switches(
    chords: Sequence[TruthChord], placed: Sequence[TabNote], held: Sequence[TabNote]
) -> tuple[int, int, int]:
    """Pitches repeated while a chord lasts, and how many change string in the
    mapper's notes and in the held ones.

    The groups come from the mapper's notes alone. Holding changes no onset or
    index, so both sides are read from the same groups.
    """
    repeated = before = after = 0
    for first, second in pairwise(onset_groups(placed)):
        if min(len(first), len(second)) < MIN_VOICING_NOTES:
            continue
        # Two groups with no chord have the same label, so they count.
        if label_at(chords, placed[first[0]].onset) != label_at(
            chords, placed[second[0]].onset
        ):
            continue
        repeated += len(_pitches(placed, first) & _pitches(placed, second))
        before += _moved(placed, first, second)
        after += _moved(held, first, second)
    return repeated, before, after


def _moved(
    notes: Sequence[TabNote], first: Sequence[int], second: Sequence[int]
) -> int:
    """Pitches in both groups that left one string and took another.

    A pitch can sound on two strings at once. One of them falling silent, or
    joining in, is not a move.
    """
    was, now = _strings(notes, first), _strings(notes, second)
    return sum(
        bool(was[pitch] - now[pitch] and now[pitch] - was[pitch])
        for pitch in was.keys() & now.keys()
    )


def _strings(notes: Sequence[TabNote], group: Sequence[int]) -> dict[int, set[int]]:
    strings: dict[int, set[int]] = defaultdict(set)
    for i in group:
        strings[notes[i].midi].add(notes[i].string)
    return strings


def _pitches(notes: Sequence[TabNote], group: Sequence[int]) -> set[int]:
    return {notes[i].midi for i in group}


def _pitch_f1(excerpt: Excerpt, result: StrummingResult) -> tuple[int, float, float]:
    """Listed strums with true notes near them, and their F1 scores summed:
    for the notes each strum has, and for the shape drawn in their place."""
    strums = 0
    own_f1 = drawn_f1 = 0.0
    for shape in (s for p in result.passages for s in p.shapes):
        drawn = {
            pitch_of(string, fret, STANDARD_TUNING)
            for string, fret in enumerate(shape.frets)
            if fret is not None
        }
        for strum in shape.strums:
            start = strum.onset - TRUTH_BEFORE_SEC
            end = strum.onset + TRUTH_AFTER_SEC
            true = {n.midi for n in excerpt.notes if start <= n.onset <= end}
            if not true:
                continue
            strums += 1
            own_f1 += _f1(_pitches(result.notes, strum.notes), true)
            drawn_f1 += _f1(drawn, true)
    return strums, own_f1, drawn_f1


def _f1(estimated: set[int], true: set[int]) -> float:
    return 2 * len(estimated & true) / (len(estimated) + len(true))


def _changes_caught(chords: Sequence[TruthChord], passage: StrummedPassage) -> Tally:
    """Of neighbouring listed strums whose performed chords differ, those where
    the second belongs to a new shape."""
    strums = [
        (index, label_at(chords, strum.onset + LABEL_LEAD_SEC))
        for index, shape in enumerate(passage.shapes)
        for strum in shape.strums
    ]
    caught = [
        shape != next_shape
        for (shape, label), (next_shape, next_label) in pairwise(strums)
        if label != next_label and NO_CHORD not in (label, next_label)
    ]
    return Tally(sum(caught), len(caught))
