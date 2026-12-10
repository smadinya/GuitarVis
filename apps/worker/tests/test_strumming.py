"""Finding strummed passages in placed notes."""

from guitarvis_core.contracts import TabNote
from guitarvis_worker.onsets import onset_groups
from guitarvis_worker.strumming import strum_runs
from strum_fixture import G, pick, strums


def runs(notes: list[TabNote]) -> list[list[int]]:
    return strum_runs(notes, onset_groups(notes))


def test_four_strums_make_a_run_and_three_do_not() -> None:
    assert runs(strums(0, G, G, G, G)) == [[0, 1, 2, 3]]
    assert runs(strums(0, G, G, G)) == []


def test_an_arpeggio_is_not_strummed() -> None:
    assert runs([pick(0.2 * i, i % 6, 0) for i in range(24)]) == []


def test_a_run_breaks_at_a_gap_over_two_seconds() -> None:
    first = strums(0, G, G, G, G)  # the last strum starts at 1.5
    assert len(runs(first + strums(3.5, G, G, G, G))) == 1
    assert len(runs(first + strums(3.6, G, G, G, G))) == 2


def test_one_group_between_strums_is_allowed_and_two_are_not() -> None:
    first, second = strums(0, G, G, G, G), strums(2, G, G, G, G)
    assert runs([*first, pick(1.75, 0, 3), *second]) == [[0, 1, 2, 3, 5, 6, 7, 8]]
    assert len(runs([*first, pick(1.7, 0, 3), pick(1.8, 1, 2), *second])) == 2
