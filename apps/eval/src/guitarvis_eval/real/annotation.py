"""A real-song annotation: one JSON file of truth notes and chords, in seconds.

Standard-library reader in the style of `dataset.py`. It refuses anything that
would make a truth note dishonest: a fret that does not make its pitch, a note
outside the window, a tuning the mapper does not assume.
"""

import json
import math
from pathlib import Path

from guitarvis_core.fretboard import pitch_of
from guitarvis_core.tabdoc import STANDARD_TUNING

from guitarvis_eval.dataset import Excerpt, TruthChord, TruthNote


class AnnotationError(Exception):
    """An annotation that cannot serve as ground truth."""


def _seconds(value: object) -> float:
    """A finite number of seconds; bools and NaN are not seconds."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ValueError("seconds must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("seconds must be finite")
    return number


def read_annotation(
    path: Path,
    *,
    excerpt_id: str,
    cell_label: str,
    duration: float,
    offset: float = 0.0,
) -> Excerpt:
    """Read `path` as an Excerpt. `duration` is the window length in seconds.

    `offset` is added to every note and chord time: the shifted times are the
    ones scored against the audio. The raw notes must fit the window; after the
    shift, a note whose onset leaves the window is dropped and one whose tail
    passes the end is clipped to it.
    """

    def refuse(reason: str) -> AnnotationError:
        return AnnotationError(f"{excerpt_id}: {reason}")

    try:
        raw = json.loads(path.read_text())
        tuning = list(raw["tuning"])
        raw_notes = raw["notes"]
        raw_chords = raw.get("chords", [])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise refuse(f"cannot read annotation {path.name}: {error!r}") from error

    if tuning != list(STANDARD_TUNING):
        raise refuse(f"tuning {tuning} is not standard {list(STANDARD_TUNING)}")
    if not raw_notes:
        raise refuse("annotation has no notes")

    notes: list[TruthNote] = []
    try:
        for entry in raw_notes:
            onset = _seconds(entry["onset"])
            length = _seconds(entry["duration"])
            midi = int(entry["midi"])
            string = int(entry["string"])
            fret = int(entry["fret"])
            # The annotation itself must fit the window, offset or not.
            if onset < 0 or length <= 0 or onset + length > duration:
                raise refuse(
                    f"note at {onset}s for {length}s lies outside the "
                    f"0-{duration}s window"
                )
            produced = pitch_of(string, fret, tuning)
            if produced != midi:
                raise refuse(
                    f"string {string} fret {fret} makes MIDI {produced}, "
                    f"not {midi} (note at {onset}s)"
                )
            # The gate's offset may then push an edge note out: drop a note
            # whose onset leaves the window, clip a tail that runs past the end.
            shifted = onset + offset
            if shifted < 0 or shifted >= duration:
                continue
            notes.append(
                TruthNote(
                    onset=shifted,
                    duration=min(length, duration - shifted),
                    midi=midi,
                    string=string,
                )
            )
        chords = [
            TruthChord(
                start=_seconds(c["start"]) + offset,
                end=_seconds(c["end"]) + offset,
                label=str(c["label"]),
            )
            for c in raw_chords
        ]
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise refuse(f"malformed entry: {error!r}") from error

    if not notes:
        raise refuse("annotation has no notes inside the window after the offset")
    notes.sort(key=lambda n: (n.onset, n.string))
    chords.sort(key=lambda c: (c.start, c.end))
    return Excerpt(
        name=excerpt_id,
        player=excerpt_id,
        style=cell_label,
        duration=duration,
        notes=notes,
        chords=chords,
    )
