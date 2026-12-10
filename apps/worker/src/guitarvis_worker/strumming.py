"""Where the guitar is strummed rather than picked.

Not a stage. Like `loudness.py`, it imports no stage, uses only the standard
library and is not cached, so it runs in CI without the ml extra and no
stage's cached output changes. It runs after the fretboard mapper, from the
notes the mapper placed, so any transcriber and any mapper gets it. See
spec 014, *Where it runs* and *Finding passages*.
"""

from collections.abc import Sequence

from guitarvis_core.contracts import TabNote

MIN_STRINGS = 3  # different strings a group needs to be a strum
MAX_GAP_SEC = 2.0  # between the first onsets of consecutive strums in a run
MAX_BETWEEN = 1  # other onset groups allowed between consecutive strums
MIN_STRUMS = 4  # strums a run needs to be a passage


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
