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


# Am's E3 and A3 a string lower, as the mapper sometimes places them.
DRIFTED = [pick(1.0, 1, 7), pick(1.01, 2, 7), pick(1.015, 4, 1), pick(1.02, 5, 0)]
