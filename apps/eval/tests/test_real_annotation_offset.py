"""The gate's offset may push truth notes past the window: clip or drop them.

Only the offset shift is forgiven. A note outside the window in the raw
annotation is still refused.
"""

import json
from pathlib import Path

import pytest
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


def write(tmp_path: Path, notes) -> Path:
    path = tmp_path / "ann.json"
    path.write_text(
        json.dumps({"tuning": STANDARD, "capo": 0, "notes": notes, "chords": []})
    )
    return path


def read(path: Path, duration: float, offset: float):
    return read_annotation(
        path, excerpt_id="O1", cell_label="c", duration=duration, offset=offset
    )


def test_a_tail_note_the_offset_pushes_past_the_end_is_clipped(tmp_path):
    path = write(tmp_path, [note(onset=1.0), note(onset=28.502, duration=1.495)])
    excerpt = read(path, duration=29.997, offset=0.0232)
    last = excerpt.notes[-1]
    assert last.onset == pytest.approx(28.5252)
    assert last.onset + last.duration == pytest.approx(29.997)
    assert len(excerpt.notes) == 2


def test_a_note_whose_shifted_onset_passes_the_end_is_dropped(tmp_path):
    path = write(tmp_path, [note(onset=1.0), note(onset=9.9, duration=0.05)])
    excerpt = read(path, duration=10.0, offset=0.2)
    assert [n.onset for n in excerpt.notes] == pytest.approx([1.2])


def test_a_negative_offset_drops_a_note_at_onset_zero(tmp_path):
    path = write(tmp_path, [note(onset=0.0), note(onset=1.0)])
    excerpt = read(path, duration=10.0, offset=-0.1)
    assert [n.onset for n in excerpt.notes] == pytest.approx([0.9])


def test_dropping_every_note_is_refused_as_no_notes(tmp_path):
    path = write(tmp_path, [note(onset=0.0)])
    with pytest.raises(AnnotationError, match="no notes"):
        read(path, duration=10.0, offset=-0.1)


def test_a_raw_note_outside_the_window_is_still_refused_at_offset_zero(tmp_path):
    path = write(tmp_path, [note(onset=9.8, duration=0.5)])
    with pytest.raises(AnnotationError, match="outside"):
        read(path, duration=10.0, offset=0.0)
    path = write(tmp_path, [note(onset=10.5, duration=0.5)])
    with pytest.raises(AnnotationError, match="outside"):
        read(path, duration=10.0, offset=0.0)


def test_a_raw_note_outside_the_window_is_refused_even_with_an_offset(tmp_path):
    path = write(tmp_path, [note(onset=9.8, duration=0.5)])
    with pytest.raises(AnnotationError, match="outside"):
        read(path, duration=10.0, offset=-0.01)


def test_the_pitch_invariant_still_holds_for_shifted_notes(tmp_path):
    path = write(tmp_path, [note(midi=53)])
    with pytest.raises(AnnotationError, match="makes MIDI"):
        read(path, duration=10.0, offset=0.1)
