"""A note that starts before the window is dropped, even if it sounds into it."""

import pytest
from guitarvis_eval.real.midiimport import import_midi
from test_real_midiimport import write_smf


def test_a_note_starting_before_the_window_but_sounding_into_it_is_dropped(tmp_path):
    f = write_smf(tmp_path / "a.mid", {
        "E": [(960, 1920, 40)],  # 0.5-1.5 s: starts before start=1.0
        "A": [(1920, 960, 47)],  # 1.0-1.5 s: starts at the window, kept
    })  # fmt: skip
    out = import_midi(f, start=1.0, end=3.0)
    assert [(n["midi"], n["onset"]) for n in out.annotation["notes"]] == [(47, 0.0)]
    assert out.annotation["notes"][0]["duration"] == pytest.approx(0.5)
    assert (out.clipped, out.dropped) == (0, 1)
