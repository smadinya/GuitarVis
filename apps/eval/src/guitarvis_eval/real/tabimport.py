"""Published tab as truth: a tab collector's strings and frets, in seconds.

A score's strings and frets are the player's own choices, so they are kept as
written; only the time axis is converted. Beats and bars exist inside this
module and nowhere else: every position leaves as seconds, through the score's
own tempo map (invariant 2). Repeats are not unrolled and swing is not applied;
`ImportedTab.tempo_map_note` says what the conversion assumed.

MusicXML is read with the standard library. Guitar Pro goes through
PyGuitarPro (`guitarvis-eval[real]`), imported only when it is used.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guitarvis_core.fretboard import pitch_of
from guitarvis_core.tabdoc import STANDARD_TUNING

from guitarvis_eval.dataset import TruthChord

_SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_STEP_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_GP_TICKS_PER_QUARTER = 960
_KIND_SUFFIX = {
    "major": "",
    "minor": "m",
    "dominant": "7",
    "major-seventh": "maj7",
    "minor-seventh": "m7",
    "diminished": "dim",
    "augmented": "aug",
    "suspended-second": "sus2",
    "suspended-fourth": "sus4",
}


class TabImportError(Exception):
    """A score that cannot serve as truth."""


@dataclass(frozen=True)
class ImportedNote:
    """A truth note that also keeps the tab's fret (from the nut)."""

    onset: float  # seconds from the start of the selected bars
    duration: float
    midi: int
    string: int  # 0 is the lowest string, as in tabdoc.Note
    fret: int


@dataclass
class ImportedTab:
    notes: list[ImportedNote]
    chords: list[TruthChord]
    tuning: list[str]
    tempo_map_note: str
    capo: int = 0
    repeats: int = 0  # repeat signs, endings and jumps in the selected bars
    extras: dict[str, Any] = field(default_factory=dict)


def _midi_name(midi: int) -> str:
    return f"{_SHARP_NAMES[midi % 12]}{midi // 12 - 1}"


def _check_bars(start_bar: int, end_bar: int) -> None:
    if start_bar < 1 or end_bar < start_bar:
        raise TabImportError(f"bad bar range {start_bar}-{end_bar}")


def _seconds(
    ticks: float, tempos: list[tuple[float, float]], per_quarter: float
) -> float:
    """Seconds at `ticks`, given ascending (tick, quarter-bpm) tempo changes."""
    total = 0.0
    for i, (at, bpm) in enumerate(tempos):
        if at >= ticks:
            break
        nxt = tempos[i + 1][0] if i + 1 < len(tempos) else float("inf")
        total += (min(ticks, nxt) - at) / per_quarter * 60.0 / bpm
    return total


class _Open:
    """Notes still sounding into a tie: (string, fret) -> index into notes."""

    def __init__(self) -> None:
        self.by_key: dict[tuple[int, int], int] = {}


def _finish(
    raw: list[tuple[float, float, int, int, int, bool, bool]],
    tuning: list[str],
) -> list[ImportedNote]:
    """Merge ties. `raw` is (onset, end, string, fret, _, tie_stop, tie_start)."""
    notes: list[list[float]] = []
    open_ties: dict[tuple[int, int], int] = {}
    for onset, end, string, fret, _, tie_stop, tie_start in sorted(raw):
        key = (string, fret)
        if tie_stop and key in open_ties:
            idx = open_ties[key]
            notes[idx][1] = end
            if not tie_start:
                del open_ties[key]
            continue
        if tie_stop:
            # Tied in from before the selected bars: its attack is outside
            # them, so there is no onset to score here (as in import_guitarpro).
            continue
        notes.append([onset, end, string, fret])
        if tie_start:
            open_ties[key] = len(notes) - 1
    out = []
    for o, e, s_raw, f_raw in notes:
        s, f = int(s_raw), int(f_raw)
        out.append(
            ImportedNote(
                onset=o,
                duration=e - o,
                midi=pitch_of(s, f, tuning),
                string=s,
                fret=f,
            )
        )
    return out


def _children(el: ET.Element, tag: str) -> list[ET.Element]:
    return el.findall(tag)


def _text(el: ET.Element | None, default: str = "") -> str:
    return (el.text or default).strip() if el is not None else default


def _chord_label(harmony: ET.Element) -> str:
    root = harmony.find("root")
    if root is None:
        return ""
    label = _text(root.find("root-step")) + _alter(root.find("root-alter"))
    kind = harmony.find("kind")
    if kind is not None:
        label += kind.get("text") or _KIND_SUFFIX.get(_text(kind), _text(kind))
    bass = harmony.find("bass")
    if bass is not None:
        label += "/" + _text(bass.find("bass-step")) + _alter(bass.find("bass-alter"))
    return label


def _alter(el: ET.Element | None) -> str:
    n = int(float(_text(el, "0")))
    return "#" * n if n > 0 else "b" * -n


def _xml_tuning(details: ET.Element | None) -> list[str]:
    if details is None:
        return list(STANDARD_TUNING)
    if not details.findall("staff-tuning"):
        lines = int(_text(details.find("staff-lines"), "6"))
        if lines != len(STANDARD_TUNING):
            raise TabImportError(f"a {lines}-string part is not a 6-string guitar")
        return list(STANDARD_TUNING)
    tunings = sorted(
        details.findall("staff-tuning"), key=lambda t: int(t.get("line", "0"))
    )
    names = []
    for t in tunings:
        midi = (
            (int(_text(t.find("tuning-octave"))) + 1) * 12
            + _STEP_SEMITONES[_text(t.find("tuning-step"))]
            + int(float(_text(t.find("tuning-alter"), "0")))
        )
        names.append(_midi_name(midi))
    return names


def import_musicxml(
    path: Path, *, start_bar: int, end_bar: int, allow_repeats: bool = False
) -> ImportedTab:
    """Read bars `start_bar`..`end_bar` (1-based, inclusive) of a MusicXML tab.

    Onsets are seconds from the start of `start_bar`. The part must carry a
    tempo and, on each note, `<technical><string>`/`<fret>`.
    """
    _check_bars(start_bar, end_bar)
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as error:
        raise TabImportError(f"cannot read {path.name}: {error!r}") from error
    part = root.find("part")
    if part is None:
        raise TabImportError(f"{path.name}: no <part>")

    tuning = list(STANDARD_TUNING)
    capo = 0
    divisions = 1.0
    tempo: float | None = None
    measure_start = 0.0  # absolute seconds at the current measure's start
    region_start = 0.0
    region_end = 0.0
    raw: list[tuple[float, float, int, int, int, bool, bool]] = []
    harmonies: list[tuple[float, str]] = []
    changes = 0
    repeats = 0

    for number, measure in enumerate(part.findall("measure"), start=1):
        for attrs in measure.findall("attributes"):
            if attrs.find("divisions") is not None:
                divisions = float(_text(attrs.find("divisions")))
            details = attrs.find("staff-details")
            if details is not None:
                tuning = _xml_tuning(details)
                capo = int(_text(details.find("capo"), "0"))
                _require_no_capo(path, capo)
        # (position in divisions, bpm) segments for this measure
        segments: list[tuple[float, float | None]] = [(0.0, tempo)]
        events: list[tuple[str, float, Any]] = []
        pos = last = longest = 0.0
        for el in measure:
            sound = el.find("sound") if el.tag == "direction" else el
            if sound is not None and sound.tag == "sound" and sound.get("tempo"):
                new = float(sound.get("tempo", "0"))
                if tempo is not None and new != tempo:
                    changes += 1
                tempo = new
                if pos == 0.0 and segments[-1][0] == 0.0:
                    segments[-1] = (0.0, tempo)
                else:
                    segments.append((pos, tempo))
            elif el.tag == "harmony":
                events.append(("harmony", pos, _chord_label(el)))
            elif el.tag == "backup":
                pos -= float(_text(el.find("duration"), "0"))
            elif el.tag == "forward":
                pos += float(_text(el.find("duration"), "0"))
            elif el.tag == "note":
                if el.find("grace") is not None:
                    continue
                dur = float(_text(el.find("duration"), "0"))
                start = last if el.find("chord") is not None else pos
                if el.find("rest") is None:
                    events.append(("note", start, (el, dur)))
                if el.find("chord") is None:
                    last = pos
                    pos += dur
                longest = max(longest, start + dur, pos)
            longest = max(longest, pos)

        if tempo is None:
            raise TabImportError(f"{path.name}: no tempo before bar {number}")
        if segments[0][1] is None:
            segments[0] = (0.0, tempo)
        table = [(p * 1.0, float(b or tempo)) for p, b in segments]

        def at(p: float, table=table, base=measure_start, per=divisions) -> float:
            return base + _seconds(p, table, per)

        in_region = start_bar <= number <= end_bar
        if number == start_bar:
            region_start = measure_start
        if in_region:
            repeats += _xml_repeats(measure)
            region_end = at(longest)
            for kind, p, payload in events:
                if kind == "harmony":
                    harmonies.append((at(p), payload))
                    continue
                note, dur = payload
                tech = note.find("notations/technical")
                if (
                    tech is None
                    or tech.find("string") is None
                    or tech.find("fret") is None
                ):
                    raise TabImportError(
                        f"{path.name}: bar {number} has a note without string/fret"
                    )
                low = len(tuning) - int(_text(tech.find("string")))
                if not 0 <= low < len(tuning):
                    raise TabImportError(
                        f"{path.name}: bar {number}: string out of range"
                    )
                ties = {t.get("type") for t in note.findall("tie")}
                raw.append(
                    (
                        at(p),
                        at(p + dur),
                        low,
                        int(_text(tech.find("fret"))),
                        0,
                        "stop" in ties,
                        "start" in ties,
                    )
                )
        measure_start = at(longest)
        if number == end_bar:
            break
    else:
        if number < end_bar:
            raise TabImportError(
                f"{path.name}: has {number} bars, wanted up to {end_bar}"
            )

    notes = [
        ImportedNote(n.onset - region_start, n.duration, n.midi, n.string, n.fret)
        for n in _finish(raw, tuning)
    ]
    chords = _chords(harmonies, region_start, region_end)
    _require_standard(path, tuning)
    _check_repeats(path, repeats, allow_repeats)
    return ImportedTab(
        notes=notes,
        chords=chords,
        tuning=tuning,
        capo=capo,
        repeats=repeats,
        tempo_map_note=_note(changes, repeats),
    )


def _note(changes: int, repeats: int) -> str:
    note = f"tempo from score ({changes} change(s)), no swing"
    if repeats:
        return f"{note}, {repeats} repeat sign(s) in selected bars, not unrolled"
    return note


def _require_standard(path: Path, tuning: list[str]) -> None:
    if tuning != list(STANDARD_TUNING):
        raise TabImportError(
            f"{path.name}: tuning {tuning} is not 6-string standard "
            f"{list(STANDARD_TUNING)}"
        )


def _require_no_capo(path: Path, capo: int) -> None:
    # Spec 016 v1 is standard tuning only. Guitar Pro counts frets from the
    # capo, so taking them from the nut would put every pitch off by the capo;
    # rather than guess either convention, v1 refuses a capo'd tab.
    if capo != 0:
        raise TabImportError(
            f"{path.name}: capo {capo}; v1 imports tabs without a capo only"
        )


def _check_repeats(path: Path, repeats: int, allow: bool) -> None:
    if repeats and not allow:
        raise TabImportError(
            f"{path.name}: {repeats} repeat sign(s) in the selected bars; the "
            "audio would play them again and the truth would drift. Pick bars "
            "without repeats or pass allow_repeats=True"
        )


_JUMPS = ("dacapo", "dalsegno", "tocoda", "fine", "segno", "coda")


def _xml_repeats(measure: ET.Element) -> int:
    count = len(measure.findall("barline/repeat"))
    count += sum(
        1 for e in measure.findall("barline/ending") if e.get("type") == "start"
    )
    for sound in measure.iter("sound"):
        count += sum(1 for j in _JUMPS if sound.get(j) is not None)
    return count


def _chords(
    harmonies: list[tuple[float, str]], region_start: float, region_end: float
) -> list[TruthChord]:
    harmonies = sorted(h for h in harmonies if h[1])
    out = []
    for i, (start, label) in enumerate(harmonies):
        end = harmonies[i + 1][0] if i + 1 < len(harmonies) else region_end
        if end > start:
            out.append(TruthChord(start - region_start, end - region_start, label))
    return out


def import_guitarpro(
    path: Path,
    *,
    track: int,
    start_bar: int,
    end_bar: int,
    allow_repeats: bool = False,
) -> ImportedTab:
    """Read bars `start_bar`..`end_bar` (1-based, inclusive) of one GP track.

    Onsets are seconds from the start of `start_bar`. Needs the `real` extra.
    Tempo changes are the song tempo plus every tempo mix-table change on any
    track. A capo (the track's offset) is refused.
    """
    import guitarpro  # lazy: an optional extra

    _check_bars(start_bar, end_bar)
    try:
        song = guitarpro.parse(str(path))
    except Exception as error:  # PyGuitarPro raises several types
        raise TabImportError(f"cannot read {path.name}: {error!r}") from error
    if not 0 <= track < len(song.tracks):
        raise TabImportError(f"{path.name}: no track {track}")
    t = song.tracks[track]
    headers = song.measureHeaders
    if end_bar > len(headers):
        raise TabImportError(f"{path.name}: has {len(headers)} bars, wanted {end_bar}")

    tempo_changes: dict[int, float] = {headers[0].start: float(song.tempo)}
    for other in song.tracks:
        for m in other.measures:
            for voice in m.voices:
                for beat in voice.beats:
                    mix = beat.effect.mixTableChange
                    if mix is not None and mix.tempo is not None:
                        tempo_changes[beat.start] = float(mix.tempo.value)
    base = float(headers[0].start)  # Guitar Pro starts bar 1 at one quarter
    tempos = sorted((k - base, v) for k, v in tempo_changes.items())

    def at(tick: float) -> float:
        return _seconds(tick - base, tempos, _GP_TICKS_PER_QUARTER)

    strings = sorted(t.strings, key=lambda s: s.number, reverse=True)  # low first
    tuning = [_midi_name(s.value) for s in strings]
    _require_standard(path, tuning)
    _require_no_capo(path, int(t.offset))
    repeats = 0
    for h in headers[start_bar - 1 : end_bar]:
        repeats += int(bool(h.isRepeatOpen)) + int(h.repeatClose > 0)
        repeats += int(bool(h.repeatAlternative))
        repeats += int(h.direction is not None) + int(h.fromDirection is not None)
    _check_repeats(path, repeats, allow_repeats)
    region_start = at(headers[start_bar - 1].start)
    lo, hi = headers[start_bar - 1].start, headers[end_bar - 1].end

    raw: list[tuple[float, float, int, int, int, bool, bool]] = []
    for m in t.measures[start_bar - 1 : end_bar]:
        for voice in m.voices:
            for beat in voice.beats:
                if not lo <= beat.start < hi:
                    continue
                for n in beat.notes:
                    if n.type == guitarpro.models.NoteType.rest:
                        continue
                    low = len(strings) - n.string
                    is_tie = n.type == guitarpro.models.NoteType.tie
                    fret = n.value
                    if is_tie:
                        fret = -1  # resolved against the open tie below
                    raw.append(
                        (
                            at(beat.start),
                            at(beat.start + beat.duration.time),
                            low,
                            fret,
                            0,
                            is_tie,
                            False,
                        )
                    )
    notes = _merge_gp_ties(raw, tuning, region_start)
    return ImportedTab(
        notes=notes,
        chords=[],
        tuning=tuning,
        capo=0,
        repeats=repeats,
        tempo_map_note=_note(max(len(tempos) - 1, 0), repeats),
    )


def _merge_gp_ties(
    raw: list[tuple[float, float, int, int, int, bool, bool]],
    tuning: list[str],
    region_start: float,
) -> list[ImportedNote]:
    """Guitar Pro marks a tie by note type; the previous note on that string
    is the one it extends. Everything else is a plain note."""
    kept: list[list[float | int]] = []
    last_on: dict[int, int] = {}
    for onset, end, string, fret, _, is_tie, _ in sorted(raw):
        if is_tie and string in last_on:
            kept[last_on[string]][1] = end
            continue
        if is_tie:
            continue  # a tie into the region from before it has no start here
        kept.append([onset, end, string, fret])
        last_on[string] = len(kept) - 1
    return [
        ImportedNote(
            onset=float(o) - region_start,
            duration=float(e) - float(o),
            midi=pitch_of(int(s), int(f), tuning),
            string=int(s),
            fret=int(f),
        )
        for o, e, s, f in kept
    ]


def to_annotation_json(tab: ImportedTab, *, window_start: float) -> dict[str, Any]:
    """The JSON `read_annotation` accepts.

    `window_start` is a time in the tab's own seconds (from the start of the
    imported bars): the audio excerpt's window begins there. Every onset and
    chord edge is shifted by `-window_start`, so the window starts at 0. A note
    that begins before `window_start` cannot be placed in the window and is
    dropped; a chord is clipped to start at 0. Nothing is clipped at the far
    end: the caller picks the window length when it reads the file back.
    """
    if window_start < 0:
        raise TabImportError(f"window_start {window_start} is negative")
    for n in tab.notes:
        if pitch_of(n.string, n.fret, tab.tuning) != n.midi:
            raise TabImportError(f"note at {n.onset}s: fret does not make its pitch")
    return {
        "tuning": list(tab.tuning),
        "capo": tab.capo,
        "notes": [
            {
                "onset": round(n.onset - window_start, 6),
                "duration": round(n.duration, 6),
                "midi": n.midi,
                "string": n.string,
                "fret": n.fret,
            }
            for n in tab.notes
            if n.onset >= window_start
        ],
        "chords": [
            {
                "start": round(max(c.start - window_start, 0.0), 6),
                "end": round(c.end - window_start, 6),
                "label": c.label,
            }
            for c in tab.chords
            if c.end > window_start
        ],
    }
