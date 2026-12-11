"""Grouping placed notes by onset, shared by loudness and strumming."""

from collections.abc import Sequence

from guitarvis_core.contracts import VOICING_WINDOW_SEC, TabNote


def onset_groups(notes: Sequence[TabNote]) -> list[list[int]]:
    """Indices of `notes` grouped by onset, each group in onset order.

    A note joins the current group when it is within the window of the
    group's *first* note, by the mapper's rule for voicings. Anchored there, a
    fast run cannot chain into one group, and a group spans at most the window.

    The groups are of the notes the mapper kept, so they can differ from its
    voicings. If it dropped a voicing's first note, the rest anchor on the
    next one, and may take in the start of the next voicing. This is rare. It
    costs loudness a shared swing size. It can give strumming a strum that
    mixes two fingerings, so a strum with two notes on one string never sets a
    shape there.
    """
    groups: list[list[int]] = []
    first = 0.0
    for index in sorted(range(len(notes)), key=lambda i: notes[i].onset):
        onset = notes[index].onset
        if groups and onset - first <= VOICING_WINDOW_SEC:
            groups[-1].append(index)
        else:
            groups.append([index])
            first = onset
    return groups
