"""EGSet12 truth: a tiny JAMS in, an annotation `read_annotation` accepts."""

import json

import pytest
from guitarset_fixture import write_jams
from guitarvis_eval.real.annotation import read_annotation
from guitarvis_eval.real.jamsimport import JamsImportError, import_jams


def test_fret_comes_from_midi_and_string(tmp_path):
    path = write_jams(tmp_path, "x", notes=[(1.0, 0.5, 52, 1), (2.0, 0.5, 40, 0)])
    got = import_jams(path)
    by_string = {n["string"]: n for n in got.annotation["notes"]}
    assert by_string[1]["fret"] == 7  # A2 (45) + 7 = 52
    assert by_string[0]["fret"] == 0
    assert got.annotation["capo"] == 0 and got.annotation["chords"] == []
    assert (got.clipped, got.dropped) == (0, 0)


def test_notes_past_the_duration_are_dropped_or_clipped(tmp_path):
    path = write_jams(
        tmp_path, "x", duration=10.0,
        notes=[(1.0, 0.5, 40, 0), (9.95, 0.1, 40, 0), (10.0, 0.2, 40, 0),
               (10.05, 0.2, 40, 0)],
    )  # fmt: skip
    got = import_jams(path)
    assert (got.clipped, got.dropped) == (1, 2)
    assert len(got.annotation["notes"]) == 2
    assert all(n["onset"] + n["duration"] <= 10.0 for n in got.annotation["notes"])


def test_a_fret_out_of_range_is_refused(tmp_path):
    path = write_jams(tmp_path, "x", notes=[(1.0, 0.5, 70, 0)])  # fret 30
    with pytest.raises(JamsImportError):
        import_jams(path)
    low = write_jams(tmp_path, "y", notes=[(1.0, 0.5, 39, 0)])  # fret -1
    with pytest.raises(JamsImportError):
        import_jams(low)


def test_a_non_finite_time_is_refused(tmp_path):
    path = write_jams(tmp_path, "x", notes=[(1.0, 0.5, 40, 0)])
    doc = json.loads(path.read_text())
    for a in doc["annotations"]:
        if a["namespace"] == "note_midi" and a["data"]:
            a["data"][0]["time"] = float("nan")
    path.write_text(json.dumps(doc))
    with pytest.raises(JamsImportError):
        import_jams(path)


def test_the_output_round_trips_through_read_annotation(tmp_path):
    path = write_jams(
        tmp_path, "x", duration=10.0,
        notes=[(1.0, 0.5, 52, 1), (9.95, 0.1, 64, 5)],
    )  # fmt: skip
    out = tmp_path / "a.json"
    out.write_text(json.dumps(import_jams(path).annotation))
    excerpt = read_annotation(out, excerpt_id="E1", cell_label="c", duration=10.0)
    assert len(excerpt.notes) == 2
