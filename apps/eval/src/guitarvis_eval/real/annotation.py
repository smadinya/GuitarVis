"""A real-song annotation: one JSON file of truth notes and chords, in seconds.

Standard-library reader in the style of `dataset.py`. It refuses anything that
would make a truth note dishonest: a fret that does not make its pitch, a note
outside the window, a tuning the mapper does not assume.
"""

import json
from pathlib import Path

from guitarvis_core.fretboard import pitch_of
from guitarvis_core.tabdoc import STANDARD_TUNING

from guitarvis_eval.dataset import Excerpt, TruthChord, TruthNote


class AnnotationError(Exception):
    """An annotation that cannot serve as ground truth."""


def read_annotation(
    path: Path, *, excerpt_id: str, cell_label: str, duration: float
) -> Excerpt:
    """Read `path` as an Excerpt. `duration` is the window length in seconds."""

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
            n = TruthNote(
                onset=float(entry["onset"]),
                duration=float(entry["duration"]),
                midi=int(entry["midi"]),
                string=int(entry["string"]),
            )
            fret = int(entry["fret"])
            if n.onset < 0 or n.duration <= 0 or n.onset + n.duration > duration:
                raise refuse(
                    f"note at {n.onset}s for {n.duration}s lies outside the "
                    f"0-{duration}s window"
                )
            produced = pitch_of(n.string, fret, tuning)
            if produced != n.midi:
                raise refuse(
                    f"string {n.string} fret {fret} makes MIDI {produced}, "
                    f"not {n.midi} (note at {n.onset}s)"
                )
            notes.append(n)
        chords = [
            TruthChord(
                start=float(c["start"]), end=float(c["end"]), label=str(c["label"])
            )
            for c in raw_chords
        ]
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise refuse(f"malformed entry: {error!r}") from error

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
