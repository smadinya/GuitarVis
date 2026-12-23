"""The real-song annotation reader: seconds, standard tuning, honest pitches."""

import json
from pathlib import Path

import pytest
from guitarvis_eval.dataset import TruthChord, TruthNote
from guitarvis_eval.real.annotation import AnnotationError, read_annotation

STANDARD = ["E2", "A2", "D3", "G3", "B3", "E4"]


def note(onset=1.0, duration=0.5, midi=52, string=1, fret=7):
    return {
        "onset": onset,
        "duration": duration,
        "midi": midi,
        "string": string,
        "fret": fret,
    }


def write_annotation(tmp_path: Path, notes=None, chords=None, tuning=None) -> Path:
    path = tmp_path / "ann.json"
    path.write_text(
        json.dumps(
            {
                "tuning": tuning or STANDARD,
                "capo": 0,
                "notes": [note()] if notes is None else notes,
                "chords": [] if chords is None else chords,
            }
        )
    )
    return path


def read(path: Path, duration: float = 60.0):
    return read_annotation(
        path, excerpt_id="R01", cell_label="electric-clean", duration=duration
    )


def test_reads_notes_and_chords_in_seconds(tmp_path):
    path = write_annotation(
        tmp_path,
        notes=[note(onset=2.0, midi=57, string=1, fret=12), note(onset=1.5)],
        chords=[{"start": 1.5, "end": 3.1, "label": "E:min"}],
    )
    excerpt = read(path)
    assert excerpt.notes == [
        TruthNote(onset=1.5, duration=0.5, midi=52, string=1),
        TruthNote(onset=2.0, duration=0.5, midi=57, string=1),
    ]
    assert excerpt.chords == [TruthChord(start=1.5, end=3.1, label="E:min")]
    assert excerpt.player == "R01"
    assert excerpt.style == "electric-clean"
    assert excerpt.duration == 60.0


def test_refuses_a_note_whose_fret_does_not_make_its_pitch(tmp_path):
    path = write_annotation(tmp_path, notes=[note(string=1, fret=7, midi=53)])
    with pytest.raises(AnnotationError, match="R01"):
        read(path)


def test_refuses_a_note_outside_the_window(tmp_path):
    with pytest.raises(AnnotationError, match="R01"):
        read(write_annotation(tmp_path, notes=[note(onset=59.9)]), duration=60.0)
    with pytest.raises(AnnotationError, match="R01"):
        read(write_annotation(tmp_path, notes=[note(onset=-0.1)]))


def test_refuses_zero_notes(tmp_path):
    with pytest.raises(AnnotationError, match="R01"):
        read(write_annotation(tmp_path, notes=[]))


def test_refuses_nonstandard_tuning(tmp_path):
    with pytest.raises(AnnotationError, match="R01"):
        read(write_annotation(tmp_path, tuning=["D2", "A2", "D3", "G3", "B3", "E4"]))


def test_accepts_no_chords(tmp_path):
    assert read(write_annotation(tmp_path, chords=[])).chords == []


@pytest.mark.parametrize(
    "bad",
    [{"onset": float("nan")}, {"duration": float("nan")}, {"onset": float("-inf")},
     {"onset": True}, {"duration": True}],
)  # fmt: skip
def test_refuses_non_finite_or_boolean_seconds(tmp_path, bad):
    with pytest.raises(AnnotationError, match="R01"):
        read(write_annotation(tmp_path, notes=[note(**bad)]))


def test_an_offset_shifts_every_time_before_the_window_check(tmp_path):
    path = write_annotation(
        tmp_path,
        notes=[note(onset=1.0)],
        chords=[{"start": 1.0, "end": 2.0, "label": "E:min"}],
    )
    shifted = read_annotation(
        path, excerpt_id="R01", cell_label="c", duration=60.0, offset=0.3
    )
    assert shifted.notes[0].onset == pytest.approx(1.3)
    assert (shifted.chords[0].start, shifted.chords[0].end) == pytest.approx((1.3, 2.3))
    # the shifted onset, not the stored one, decides: 1.3s is past a 1.3s window,
    # so the only note is dropped and nothing is left
    with pytest.raises(AnnotationError, match="R01"):
        read_annotation(path, excerpt_id="R01", cell_label="c", duration=1.3,
                        offset=0.3)  # fmt: skip
    with pytest.raises(AnnotationError, match="R01"):
        read_annotation(path, excerpt_id="R01", cell_label="c", duration=60.0,
                        offset=-1.5)  # fmt: skip
