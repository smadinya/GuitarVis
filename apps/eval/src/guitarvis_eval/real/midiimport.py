"""Guitar-TECHS truth: a per-string MIDI file read into the annotation JSON
`read_annotation` accepts.

The file is SMF type 1: track 0 holds the tempo map, tracks named `e`, `B`,
`G`, `D`, `A`, `E` hold one string each. Fret is `midi - open string pitch`.
A string sounds one note at a time, so a note that is still on when the next
one starts on that string ends at the new onset (legato). With a window, a
note whose onset is before `start` or at or after `end` is dropped, even if it
sounds into the window; one crossing `end` is clipped to it. This importer is for
`open`-tier data only, so its errors may name a track and a count, never a
note value.

Fret is derived as midi minus the standard-tuning open string, so a retuned
recording is not detected: only a negative fret or one above 24 is refused.
"""

import math
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from guitarvis_core.fretboard import parse_pitch
from guitarvis_core.tabdoc import STANDARD_TUNING

if TYPE_CHECKING:
    import mido

MAX_FRET = 24
# Track name -> string index (E=0 ... e=5).
_STRING_OF = {"E": 0, "A": 1, "D": 2, "G": 3, "B": 4, "e": 5}


class MidiImportError(Exception):
    """A MIDI file that cannot become an annotation."""


@dataclass(frozen=True)
class MidiImport:
    annotation: dict[str, Any]
    clipped: int
    dropped: int


def _tempo_seconds(track: "mido.MidiTrack", tpb: int) -> Any:
    """A function from absolute ticks to seconds through the tempo map."""
    changes: list[tuple[int, int]] = []
    tick = 0
    for msg in track:
        tick += msg.time
        if msg.type == "set_tempo":
            changes.append((tick, msg.tempo))
    if not changes or changes[0][0] != 0:
        changes.insert(0, (0, 500000))  # the SMF default, 120 bpm
    starts = [c[0] for c in changes]
    seconds_at = [0.0]
    for i in range(1, len(changes)):
        seconds_at.append(
            seconds_at[-1] + (starts[i] - starts[i - 1]) * changes[i - 1][1] / 1e6 / tpb
        )

    def to_seconds(t: int) -> float:
        i = bisect_right(starts, t) - 1
        return seconds_at[i] + (t - starts[i]) * changes[i][1] / 1e6 / tpb

    return to_seconds


def _string_notes(track: "mido.MidiTrack", file_end: int) -> list[tuple[int, int, int]]:
    """(start tick, end tick, midi) of each note on one string, legato-cut."""
    notes: list[tuple[int, int, int]] = []
    active: tuple[int, int] | None = None  # (start tick, midi)
    tick = 0
    for msg in track:
        tick += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            if active is not None:
                notes.append((active[0], tick, active[1]))
            active = (tick, msg.note)
        elif msg.type in ("note_off", "note_on") and active is not None:
            if msg.note == active[1]:
                notes.append((active[0], tick, active[1]))
                active = None
    if active is not None:
        notes.append((active[0], file_end, active[1]))
    return [n for n in notes if n[1] > n[0]]


def import_midi(
    path: Path, *, start: float = 0.0, end: float | None = None
) -> MidiImport:
    try:
        import mido  # lazy: an optional extra
    except ImportError as error:
        raise MidiImportError(
            "reading MIDI needs the optional `real` extra: run `uv sync --extra real`"
        ) from error
    try:
        mid = mido.MidiFile(path)
    except (OSError, ValueError, EOFError, KeyError, IndexError, TypeError) as error:
        raise MidiImportError(f"cannot read the MIDI file: {error!r}") from error
    if mid.ticks_per_beat <= 0 or len(mid.tracks) != 7:
        raise MidiImportError("expected track 0 and six string tracks")
    names = [
        next((m.name for m in t if m.type == "track_name"), None)
        for t in mid.tracks[1:]
    ]
    if sorted(n or "" for n in names) != sorted(_STRING_OF):
        raise MidiImportError("the string tracks must be named e, B, G, D, A, E")
    to_seconds = _tempo_seconds(mid.tracks[0], mid.ticks_per_beat)
    file_end = max(sum(m.time for m in t) for t in mid.tracks)

    out: list[dict[str, Any]] = []
    clipped = dropped = 0
    for name, track in zip(names, mid.tracks[1:], strict=True):
        string = _STRING_OF[name or ""]
        open_pitch = parse_pitch(STANDARD_TUNING[string])
        notes = _string_notes(track, file_end)
        bad = sum(1 for _, _, midi in notes if not 0 <= midi - open_pitch <= MAX_FRET)
        if bad:
            raise MidiImportError(
                f"track {name}: {bad} notes outside frets 0-{MAX_FRET}"
            )
        for t_on, t_off, midi in notes:
            onset, offset = to_seconds(t_on), to_seconds(t_off)
            if onset < start or (end is not None and onset >= end):
                dropped += 1
                continue
            if end is not None and offset > end:
                offset = end
                clipped += 1
            length = round(offset - onset, 6)
            if length <= 0 or not math.isfinite(length):
                dropped += 1
                continue
            out.append({"onset": round(onset - start, 6), "duration": length,
                        "midi": midi, "string": string,
                        "fret": midi - open_pitch})  # fmt: skip
    out.sort(key=lambda n: (n["onset"], n["string"]))
    return MidiImport(
        annotation={
            "tuning": list(STANDARD_TUNING),
            "capo": 0,
            "notes": out,
            "chords": [],
        },
        clipped=clipped,
        dropped=dropped,
    )
