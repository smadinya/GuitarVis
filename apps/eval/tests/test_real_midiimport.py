"""Guitar-TECHS truth: per-string MIDI read into the annotation JSON."""

from pathlib import Path

import pytest
from guitarvis_eval.real.annotation import read_annotation
from guitarvis_eval.real.midiimport import MidiImportError, import_midi

mido = pytest.importorskip("mido")  # optional extra: `uv sync --extra real`

TPB = 960
NAMES = ["e", "B", "G", "D", "A", "E"]  # tracks 1..6, high to low


def write_smf(
    path: Path,
    notes: dict[str, list[tuple[int, int, int]]] | None = None,
    *,
    tempos: list[tuple[int, int]] | None = None,
    names: list[str] | None = None,
    end_tick: int | None = None,
    raw: dict[str, list[tuple[int, str, int]]] | None = None,
) -> Path:
    """`notes`: track name -> (start tick, length ticks, midi).
    `raw`: track name -> (absolute tick, "on"/"off", midi) for overlaps."""
    mid = mido.MidiFile(type=1, ticks_per_beat=TPB)
    t0 = mido.MidiTrack()
    t0.append(mido.MetaMessage("time_signature", numerator=4, denominator=4))
    last = 0
    for tick, micro in tempos or [(0, 500000)]:
        t0.append(mido.MetaMessage("set_tempo", tempo=micro, time=tick - last))
        last = tick
    mid.tracks.append(t0)
    for index, name in enumerate(names or NAMES):
        events: list[tuple[int, int, str, int]] = []
        for start, length, midi in (notes or {}).get(name, []):
            events.append((start, 1, "note_on", midi))
            events.append((start + length, 0, "note_off", midi))
        for tick, kind, midi in (raw or {}).get(name, []):
            events.append((tick, 1 if kind == "on" else 0, f"note_{kind}", midi))
        events.sort(key=lambda e: (e[0], e[1]))
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=name)])
        at = 0
        for tick, _, kind, midi in events:
            track.append(mido.Message(kind, channel=index, note=midi,
                                      velocity=64 if kind == "note_on" else 0,
                                      time=tick - at))  # fmt: skip
            at = tick
        if end_tick is not None and index == 0:
            track.append(mido.MetaMessage("end_of_track", time=max(0, end_tick - at)))
        mid.tracks.append(track)
    mid.save(path)
    return path


def test_exact_seconds_at_120_bpm_and_string_from_the_track_name(tmp_path):
    f = write_smf(tmp_path / "a.mid", {"E": [(960, 480, 40)], "e": [(0, 960, 64)]})
    out = import_midi(f)
    by_string = {n["string"]: n for n in out.annotation["notes"]}
    assert by_string[0] == {"onset": 0.5, "duration": 0.25, "midi": 40,
                            "string": 0, "fret": 0}  # fmt: skip
    assert by_string[5]["onset"] == 0.0 and by_string[5]["duration"] == 0.5
    assert by_string[5]["fret"] == 0
    assert (out.clipped, out.dropped) == (0, 0)


def test_a_tempo_change_is_honoured(tmp_path):
    # 120 bpm for the first beat (0.5 s), then 60 bpm (1 s per beat).
    f = write_smf(tmp_path / "a.mid", {"A": [(1920, 960, 45)]},
                  tempos=[(0, 500000), (960, 1000000)])  # fmt: skip
    (note,) = import_midi(f).annotation["notes"]
    assert note["onset"] == pytest.approx(0.5 + 1.0)
    assert note["duration"] == pytest.approx(1.0)


def test_legato_ends_the_previous_note_at_the_new_onset(tmp_path):
    legato = [(0, "on", 55), (960, "on", 57), (1920, "off", 55), (2400, "off", 57)]
    f = write_smf(tmp_path / "a.mid", raw={"G": legato})
    first, second = import_midi(f).annotation["notes"]
    assert first["duration"] == pytest.approx(0.5)
    assert second["onset"] == pytest.approx(0.5)
    assert second["duration"] == pytest.approx((2400 - 960) / 960 * 0.5)


def test_a_dangling_note_ends_at_the_end_of_the_file(tmp_path):
    f = write_smf(tmp_path / "a.mid", raw={"D": [(0, "on", 50)]}, end_tick=1920)
    (note,) = import_midi(f).annotation["notes"]
    assert note["duration"] == pytest.approx(1.0)


def test_window_drops_clips_and_shifts(tmp_path):
    f = write_smf(tmp_path / "a.mid", {
        "E": [(0, 480, 40),        # 0.0-0.25 before the window: dropped
              (1920, 1920, 41)],   # 1.0-2.0 starts at the window: kept
        "A": [(3360, 960, 47)],    # 1.75-2.25 crosses the end: clipped
        "D": [(3840, 480, 50)],    # 2.0, at the end: dropped
    })  # fmt: skip
    out = import_midi(f, start=1.0, end=2.0)
    assert [(n["onset"], n["midi"]) for n in out.annotation["notes"]] == [
        (0.0, 41),
        (0.75, 47),
    ]
    assert out.annotation["notes"][0]["duration"] == pytest.approx(1.0)
    assert out.annotation["notes"][1]["duration"] == pytest.approx(0.25)
    assert (out.clipped, out.dropped) == (1, 2)


@pytest.mark.parametrize("name, midi", [("E", 40 + 30), ("E", 39)])
def test_a_fret_outside_0_to_24_is_refused(tmp_path, name, midi):
    f = write_smf(tmp_path / "a.mid", {name: [(0, 480, midi)]})
    with pytest.raises(MidiImportError, match=r"track E.*1") as error:
        import_midi(f)
    assert str(midi) not in str(error.value)


def test_a_misnamed_or_missing_track_is_refused(tmp_path):
    bad = write_smf(tmp_path / "a.mid", names=["e", "B", "G", "D", "A", "X"])
    with pytest.raises(MidiImportError):
        import_midi(bad)
    short = write_smf(tmp_path / "b.mid", names=["e", "B", "G", "D", "A"])
    with pytest.raises(MidiImportError):
        import_midi(short)


def test_an_unreadable_file_is_refused(tmp_path):
    (tmp_path / "a.mid").write_bytes(b"not midi")
    with pytest.raises(MidiImportError):
        import_midi(tmp_path / "a.mid")


def test_the_output_round_trips_through_read_annotation(tmp_path):
    f = write_smf(tmp_path / "a.mid", {"B": [(0, 960, 59), (960, 480, 62)]})
    out = import_midi(f)
    import json

    ann = tmp_path / "ann.json"
    ann.write_text(json.dumps(out.annotation))
    parsed = read_annotation(ann, excerpt_id="O1", cell_label="c", duration=10.0)
    assert len(parsed.notes) == 2
