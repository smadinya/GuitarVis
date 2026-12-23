"""EGSet12 truth: one JAMS file read into the annotation JSON `read_annotation`
accepts.

The JAMS parsing is `guitarvis_eval.dataset.read_jams`; this module only turns
its notes into annotation entries. Fret is `midi - open string pitch`. Times
are seconds from the start of the audio. A few EGSet12 notes run past
`file_metadata.duration` by up to about 0.1 s: one that starts at or after the
duration is dropped, one that ends after it is clipped to it.

Fret is derived as midi minus the standard-tuning open string, so a retuned
recording is not detected: only a negative fret or one above 24 is refused.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from guitarvis_core.fretboard import parse_pitch
from guitarvis_core.tabdoc import STANDARD_TUNING

from guitarvis_eval.dataset import read_jams

MAX_FRET = 24


class JamsImportError(Exception):
    """A JAMS file that cannot become an annotation."""


@dataclass(frozen=True)
class JamsImport:
    annotation: dict[str, Any]
    clipped: int
    dropped: int


def import_jams(path: Path) -> JamsImport:
    try:
        excerpt = read_jams(path)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise JamsImportError(f"cannot read the JAMS file: {error!r}") from error
    duration = excerpt.duration
    if not math.isfinite(duration) or duration <= 0:
        raise JamsImportError("the JAMS duration is not a positive finite number")
    notes: list[dict[str, Any]] = []
    clipped = dropped = 0
    for n in excerpt.notes:
        if not (math.isfinite(n.onset) and math.isfinite(n.duration)):
            raise JamsImportError(f"note at {n.onset}s has a non-finite time")
        if not 0 <= n.string < len(STANDARD_TUNING):
            raise JamsImportError(f"string {n.string} is outside 0-5")
        fret = n.midi - parse_pitch(STANDARD_TUNING[n.string])
        if not 0 <= fret <= MAX_FRET:
            raise JamsImportError(
                f"note at {n.onset}s: MIDI {n.midi} on string {n.string} "
                f"is fret {fret}, outside 0-{MAX_FRET}"
            )
        if n.onset >= duration:
            dropped += 1
            continue
        length = n.duration
        if n.onset + length > duration:
            length = duration - n.onset
            clipped += 1
        onset = round(n.onset, 6)
        # Rounded down so onset + duration never exceeds the duration.
        length = math.floor(length * 1e6) / 1e6
        while onset + length > duration and length > 0:
            length = round(length - 1e-6, 6)
        if length <= 0:
            dropped += 1
            continue
        notes.append(
            {"onset": onset, "duration": length, "midi": n.midi,
             "string": n.string, "fret": fret}
        )  # fmt: skip
    return JamsImport(
        annotation={
            "tuning": list(STANDARD_TUNING),
            "capo": 0,
            "notes": notes,
            "chords": [],
        },
        clipped=clipped,
        dropped=dropped,
    )
