"""`make real-add`: own and local takes. Audio is a generated wav."""

import hashlib
import json
from pathlib import Path

import pytest
from guitarset_fixture import write_jams
from guitarvis_eval.real import add
from real_fixtures import (
    CELL,
    annotation,
    cell,
    duration,
    make_committed,
    needs_ffmpeg,
    write_wav,
)

TITLE = "Some Commercial Title"


def run(
    tmp_path: Path,
    *extra: str,
    id="T1",
    tier="own",
    song="S1",
    split="dev",
    ann: dict | None = None,
    window=("1", "5"),
):
    src = tmp_path / "my-secret-recording.wav"
    if not src.exists():
        write_wav(src, 8.0)
    ann_file = tmp_path / "ann.json"
    ann_file.write_text(json.dumps(ann or annotation()))
    return add.main([
        "--id", id, "--song", song, "--audio", str(src),
        "--annotation", str(ann_file), "--cell", CELL,
        "--window", *window, "--tier", tier, "--split", split,
        "--real-dir", str(tmp_path / "real"),
        "--committed-dir", str(tmp_path / "committed"), *extra,
    ])  # fmt: skip


def files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


@needs_ffmpeg
def test_add_writes_annotation_and_row_for_an_own_take(tmp_path):
    committed = make_committed(tmp_path, [{"id": "X1", "song": "S0", "tier": "own",
        "split": "dev", "cell": cell(), "window": {"start": 0.0, "end": 3.0}}])  # fmt: skip  # noqa: E501
    assert run(tmp_path) == 0
    wav = tmp_path / "real" / "audio" / "T1.wav"
    assert abs(duration(wav) - 4.0) < 0.05  # the window, not the whole source
    assert (committed / "annotations" / "T1.json").is_file()
    rows = json.loads((committed / "manifest.json").read_text())
    assert [r["id"] for r in rows] == ["X1", "T1"]
    assert rows[1]["window"] == {"start": 1.0, "end": 5.0}
    assert rows[1]["tier"] == "own"


@needs_ffmpeg
def test_add_local_writes_only_under_the_local_directory(tmp_path, capsys):
    committed = make_committed(tmp_path)
    before = (committed / "manifest.json").read_text()
    assert run(tmp_path, "--title", TITLE, tier="local", id="L9") == 0
    out = capsys.readouterr()
    assert "L9" in out.out
    for text in (out.out, out.err):
        assert TITLE not in text and "secret" not in text
    committed_files = files(committed)
    assert committed_files == {"manifest.json"}
    rows = json.loads((committed / "manifest.json").read_text())
    assert set(rows[0]) == {"id", "song", "tier", "split", "cell"}
    for p in committed.rglob("*"):
        if p.is_file():
            assert TITLE not in p.read_text() and "secret" not in p.read_text()
    assert before != (committed / "manifest.json").read_text()
    local = tmp_path / "real" / "local"
    assert (local / "annotations" / "L9.json").is_file()
    index = json.loads((local / "index.json").read_text())
    assert index["L9"] == {"window": [1.0, 5.0], "title": TITLE}


@needs_ffmpeg
def test_add_local_failure_names_only_the_id(tmp_path, capsys):
    make_committed(tmp_path)
    assert (
        run(tmp_path, "--title", TITLE, tier="local", id="L9", ann=annotation(fret=3))
        == 1
    )  # fret 3 on E2 is not MIDI 40
    out = capsys.readouterr()
    assert "L9" in out.err and TITLE not in out.err and "secret" not in out.err


@needs_ffmpeg
def test_add_refuses_an_existing_id(tmp_path):
    committed = make_committed(tmp_path)
    assert run(tmp_path) == 0
    snapshot = files(tmp_path)
    manifest = (committed / "manifest.json").read_text()
    assert run(tmp_path) == 1
    assert files(tmp_path) == snapshot
    assert (committed / "manifest.json").read_text() == manifest


@needs_ffmpeg
def test_add_validates_with_the_loader(tmp_path, capsys):
    committed = make_committed(tmp_path)
    assert run(tmp_path, ann=annotation(fret=3)) == 1
    assert "MIDI" in capsys.readouterr().err
    assert files(tmp_path) == {
        "my-secret-recording.wav",
        "ann.json",
        "committed/manifest.json",
    }
    assert not (tmp_path / "real").exists()
    assert json.loads((committed / "manifest.json").read_text()) == []


@needs_ffmpeg
def test_add_refuses_a_song_straddling_the_split(tmp_path):
    committed = make_committed(tmp_path)
    assert run(tmp_path, id="A1", split="dev") == 0
    assert run(tmp_path, id="B1", split="heldout") == 1
    assert [r["id"] for r in json.loads((committed / "manifest.json").read_text())] == [
        "A1"
    ]
    assert not (tmp_path / "real" / "audio" / "B1.wav").exists()


def run_tab(tmp_path: Path, xml: Path, *extra: str, id="T1"):
    src = tmp_path / "my-secret-recording.wav"
    if not src.exists():
        write_wav(src, 8.0)
    return add.main([
        "--id", id, "--song", "S1", "--audio", str(src), "--tab", str(xml),
        "--bars", "1", "1", "--cell", CELL, "--window", "1", "5",
        "--tier", "own", "--split", "dev",
        "--real-dir", str(tmp_path / "real"),
        "--committed-dir", str(tmp_path / "committed"), *extra,
    ])  # fmt: skip


def tab_xml(tmp_path: Path, repeat: bool) -> Path:
    from test_real_tabimport import measure, repeat_bar, rest, tab_note, write_xml

    body = rest(1) + tab_note(1, 0, "E", 4) + rest(2)
    if repeat:
        body += repeat_bar(1, "backward")
    return write_xml(tmp_path, measure(1, body, 120))


def onsets(path: Path) -> list[float]:
    return [n["onset"] for n in json.loads(path.read_text())["notes"]]


@needs_ffmpeg
def test_add_tab_start_shifts_onsets_by_exactly_that_much(tmp_path):
    committed = make_committed(tmp_path)
    xml = tab_xml(tmp_path, repeat=False)
    assert run_tab(tmp_path, xml, "--tab-start", "0", id="A1") == 0
    assert run_tab(tmp_path, xml, "--tab-start", "0.25", id="B1") == 0
    a = onsets(committed / "annotations" / "A1.json")
    b = onsets(committed / "annotations" / "B1.json")
    assert abs(a[0] - 0.5) < 1e-6
    assert abs((a[0] - b[0]) - 0.25) < 1e-6


@needs_ffmpeg
def test_add_tab_requires_tab_start(tmp_path, capsys):
    make_committed(tmp_path)
    assert run_tab(tmp_path, tab_xml(tmp_path, repeat=False)) == 1
    assert "--tab-start" in capsys.readouterr().err
    assert not (tmp_path / "real").exists()


@needs_ffmpeg
def test_add_tab_repeats_refused_unless_allowed(tmp_path, capsys):
    committed = make_committed(tmp_path)
    xml = tab_xml(tmp_path, repeat=True)
    assert run_tab(tmp_path, xml, "--tab-start", "0") == 1
    assert "repeat" in capsys.readouterr().err
    assert json.loads((committed / "manifest.json").read_text()) == []
    assert run_tab(tmp_path, xml, "--tab-start", "0", "--allow-repeats") == 0


@needs_ffmpeg
def test_add_local_with_corrupt_index_fails_and_leaves_nothing(tmp_path, capsys):
    committed = make_committed(tmp_path)
    index = tmp_path / "real" / "local" / "index.json"
    index.parent.mkdir(parents=True)
    index.write_text("{not json" + TITLE)
    assert run(tmp_path, "--title", TITLE, tier="local", id="L9") == 1
    out = capsys.readouterr()
    for text in (out.out, out.err):
        assert TITLE not in text and "secret" not in text
        assert str(tmp_path) not in text and "Traceback" not in text
    assert "L9" in out.err
    assert json.loads((committed / "manifest.json").read_text()) == []
    assert not (tmp_path / "real" / "audio" / "L9.wav").exists()
    assert not (tmp_path / "real" / "local" / "annotations" / "L9.json").exists()
    assert not (committed / "manifest.json.tmp").exists()


@needs_ffmpeg
def test_add_rolls_back_when_a_later_write_fails(tmp_path, monkeypatch):
    committed = make_committed(tmp_path)
    original = Path.replace

    def boom(self, target):
        if self.name == "manifest.json.tmp":
            raise OSError("disk")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", boom)
    assert run(tmp_path) == 1
    assert not (tmp_path / "real" / "audio" / "T1.wav").exists()
    assert not (committed / "annotations" / "T1.json").exists()
    assert not (committed / "manifest.json.tmp").exists()


@needs_ffmpeg
def test_add_refuses_a_source_shorter_than_the_window(tmp_path):
    committed = make_committed(tmp_path)
    assert run(tmp_path, window=("20", "24")) == 1  # source is 8 s
    assert not (tmp_path / "real").exists()
    assert json.loads((committed / "manifest.json").read_text()) == []


def everything(root: Path) -> str:
    return "".join(
        p.read_text(errors="replace") for p in root.rglob("*") if p.is_file()
    )


def test_add_local_refuses_a_title_as_the_song_and_writes_nothing(tmp_path, capsys):
    committed = make_committed(tmp_path)
    title = "Artist - Some Commercial Title"
    assert run(tmp_path, tier="local", id="L9", song=title) == 1
    out = capsys.readouterr()
    for text in (out.out, out.err):
        assert "Commercial" not in text
    assert "L9" in out.err
    assert not (tmp_path / "real").exists()
    assert json.loads((committed / "manifest.json").read_text()) == []
    assert "Commercial" not in everything(tmp_path)


def test_add_refuses_an_id_that_is_not_opaque(tmp_path, capsys):
    committed = make_committed(tmp_path)
    assert run(tmp_path, id="my-song") == 1
    assert "[A-Z]{1,2}" in capsys.readouterr().err
    assert not (tmp_path / "real").exists()
    assert json.loads((committed / "manifest.json").read_text()) == []


def test_add_refuses_a_cell_value_outside_the_grid(tmp_path, capsys):
    committed = make_committed(tmp_path)
    src = tmp_path / "src.wav"
    write_wav(src, 8.0)
    ann = tmp_path / "ann.json"
    ann.write_text(json.dumps(annotation()))
    code = add.main([
        "--id", "T1", "--song", "S1", "--audio", str(src), "--annotation", str(ann),
        "--cell", CELL.replace("capture=studio", "capture=di"),
        "--window", "1", "5", "--tier", "own", "--split", "dev",
        "--real-dir", str(tmp_path / "real"), "--committed-dir", str(committed),
    ])  # fmt: skip
    assert code == 1
    assert "cell.capture" in capsys.readouterr().err
    assert not (tmp_path / "real").exists()
    assert json.loads((committed / "manifest.json").read_text()) == []


def test_add_refuses_a_nan_window_and_keeps_the_manifest_valid_json(tmp_path, capsys):
    committed = make_committed(tmp_path)
    assert run(tmp_path, window=("nan", "5")) == 1
    assert "window must be finite" in capsys.readouterr().err
    text = (committed / "manifest.json").read_text()
    assert "NaN" not in text and json.loads(text) == []
    assert not (tmp_path / "real").exists()


def test_add_refuses_a_real_dir_inside_the_repo_that_git_does_not_ignore(
    tmp_path, capsys, monkeypatch
):
    from guitarvis_eval.real import manifest

    monkeypatch.setattr(manifest, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(manifest.shutil, "which", lambda name: None)
    committed = make_committed(tmp_path)
    assert run(tmp_path) == 1
    assert "ignored" in capsys.readouterr().err
    assert not (tmp_path / "real").exists()
    assert json.loads((committed / "manifest.json").read_text()) == []


def test_add_local_never_echoes_an_id_that_is_not_opaque(tmp_path, capsys):
    make_committed(tmp_path)
    assert run(tmp_path, tier="local", id="Secret Title") == 1
    out = capsys.readouterr()
    assert "Secret" not in out.out + out.err
    assert not (tmp_path / "real").exists()


# --- open tier, JAMS truth -------------------------------------------------


def run_open(tmp_path: Path, *extra: str, md5: str | None = None, id="E1"):
    src = tmp_path / "source.wav"
    if not src.exists():
        write_wav(src, 6.0)
    notes = [(0.5, 0.5, 52, 1), (5.95, 0.2, 40, 0), (6.1, 0.1, 40, 0)]
    jams = write_jams(tmp_path, "j", duration=6.0, notes=notes)
    digest = md5 or hashlib.md5(src.read_bytes()).hexdigest()
    return add.main([
        "--id", id, "--song", "S1", "--audio", str(src), "--jams", str(jams),
        "--cell", CELL, "--window", "0", "6", "--tier", "open", "--split", "dev",
        "--url", "https://example.org/x.wav", "--md5", digest,
        "--license", "CC BY 4.0", "--attribution", "A. Author",
        "--origin", "EGSet12 JAMS",
        "--real-dir", str(tmp_path / "real"),
        "--committed-dir", str(tmp_path / "committed"), *extra,
    ])  # fmt: skip


@needs_ffmpeg
def test_open_add_writes_annotation_audio_and_an_open_row(tmp_path):
    committed = make_committed(tmp_path)
    assert run_open(tmp_path) == 0
    assert (committed / "annotations" / "E1.json").is_file()
    assert abs(duration(tmp_path / "real" / "audio" / "E1.wav") - 6.0) < 0.05
    (row,) = json.loads((committed / "manifest.json").read_text())
    assert row["tier"] == "open"
    assert row["audio"]["license"] == "CC BY 4.0"
    assert row["audio"]["attribution"] == "A. Author"
    assert row["audio"]["url"] == "https://example.org/x.wav"
    assert row["truth"] == {
        "origin": "EGSet12 JAMS", "source": "url", "tempo_map_note": None,
        "clipped": 1, "dropped": 1,
    }  # fmt: skip


@needs_ffmpeg
def test_open_add_refuses_a_wrong_md5_and_writes_nothing(tmp_path, capsys):
    committed = make_committed(tmp_path)
    before = (committed / "manifest.json").read_text()
    assert run_open(tmp_path, md5="0" * 32) == 1
    err = capsys.readouterr().err
    assert "E1" in err and "0" * 9 not in err
    assert (committed / "manifest.json").read_text() == before
    assert files(committed) == {"manifest.json"}
    assert not (tmp_path / "real").exists() or not files(tmp_path / "real")


def test_jams_with_tab_is_refused(tmp_path):
    with pytest.raises(SystemExit):
        add.main(["--id", "E1", "--song", "S1", "--audio", "a", "--jams", "j",
                  "--tab", "t", "--cell", CELL, "--window", "0", "6",
                  "--tier", "open", "--split", "dev"])  # fmt: skip


def test_open_fields_are_required_for_open_and_rejected_elsewhere(tmp_path, capsys):
    make_committed(tmp_path)
    assert run(tmp_path, tier="open") == 1  # no --url etc.
    assert run(tmp_path, "--url", "https://example.org/x") == 1  # own + --url


def _jams_args(tmp_path: Path, tier: str, *extra: str) -> list[str]:
    jams = write_jams(tmp_path, "secret-jams", notes=[(0.5, 0.5, 40, 0)])
    src = tmp_path / "my-secret-recording.wav"
    write_wav(src, 6.0)
    return [
        "--id", "T1", "--song", "S1", "--audio", str(src), "--jams", str(jams),
        "--cell", CELL, "--window", "0", "6", "--tier", tier, "--split", "dev",
        "--real-dir", str(tmp_path / "real"),
        "--committed-dir", str(tmp_path / "committed"), *extra,
    ]  # fmt: skip


def test_jams_is_refused_cleanly_for_own(tmp_path, capsys):
    committed = make_committed(tmp_path)
    assert add.main(_jams_args(tmp_path, "own", "--bars", "1", "2")) == 1
    assert "--jams is only for --tier open" in capsys.readouterr().err
    assert files(committed) == {"manifest.json"}
    assert not (tmp_path / "real").exists()


def test_jams_is_refused_cleanly_for_local(tmp_path, capsys):
    committed = make_committed(tmp_path)
    assert add.main(_jams_args(tmp_path, "local", "--title", TITLE)) == 1
    out = capsys.readouterr()
    for text in (out.out, out.err):
        assert "secret" not in text and TITLE not in text
    assert "T1" in out.err
    assert files(committed) == {"manifest.json"}
    assert not (tmp_path / "real").exists()


@needs_ffmpeg
def test_open_row_from_an_annotation_omits_clip_counts(tmp_path):
    committed = make_committed(tmp_path)
    src = tmp_path / "source.wav"
    write_wav(src, 6.0)
    ann = tmp_path / "ann.json"
    ann.write_text(json.dumps(annotation()))
    code = add.main([
        "--id", "E1", "--song", "S1", "--audio", str(src),
        "--annotation", str(ann), "--cell", CELL, "--window", "0", "6",
        "--tier", "open", "--split", "dev", "--url", "https://example.org/x.wav",
        "--md5", hashlib.md5(src.read_bytes()).hexdigest(),
        "--license", "CC BY 4.0", "--attribution", "A", "--origin", "hand",
        "--real-dir", str(tmp_path / "real"), "--committed-dir", str(committed),
    ])  # fmt: skip
    assert code == 0
    (row,) = json.loads((committed / "manifest.json").read_text())
    assert row["truth"] == {"origin": "hand", "source": "url",
                            "tempo_map_note": None}  # fmt: skip


# --- open tier, MIDI truth and an archive member ---------------------------

MEMBER = "P3_music/audio/directinput/take_01.wav"


def _midi_setup(tmp_path: Path, member: str = MEMBER):
    pytest.importorskip("mido")  # optional extra: `uv sync --extra real`
    from real_fixtures import write_zip
    from test_real_midiimport import write_smf

    wav = tmp_path / "member.wav"
    write_wav(wav, 6.0)
    zipped = tmp_path / "P3_music.zip"
    write_zip(zipped, {member: wav.read_bytes()})
    mid = write_smf(tmp_path / "m.mid", {"E": [(960, 960, 40), (9600, 960, 41)]})
    return zipped, mid


def run_midi(tmp_path: Path, *extra: str, md5: str | None = None, member=MEMBER,
             window=("0", "4")):  # fmt: skip
    zipped, mid = _midi_setup(tmp_path, member)
    digest = md5 or hashlib.md5(zipped.read_bytes()).hexdigest()
    return add.main([
        "--id", "G1", "--song", "S1", "--audio", str(zipped), "--member", member,
        "--midi", str(mid),
        "--cell", CELL, "--window", *window, "--tier", "open", "--split", "dev",
        "--url", "https://example.org/P3_music.zip", "--md5", digest,
        "--license", "CC BY 4.0", "--attribution", "A. Author",
        "--origin", "Guitar-TECHS MIDI",
        "--real-dir", str(tmp_path / "real"),
        "--committed-dir", str(tmp_path / "committed"), *extra,
    ])  # fmt: skip


@needs_ffmpeg
def test_open_add_from_an_archive_member_and_midi(tmp_path):
    committed = make_committed(tmp_path)
    assert run_midi(tmp_path) == 0
    assert abs(duration(tmp_path / "real" / "audio" / "G1.wav") - 4.0) < 0.05
    notes = json.loads((committed / "annotations" / "G1.json").read_text())["notes"]
    assert [n["midi"] for n in notes] == [40]  # the 5.0 s note is outside the window
    (row,) = json.loads((committed / "manifest.json").read_text())
    assert row["audio"]["member"] == MEMBER
    assert (
        row["audio"]["md5"]
        == hashlib.md5((tmp_path / "P3_music.zip").read_bytes()).hexdigest()
    )
    assert row["truth"]["dropped"] == 1 and row["truth"]["clipped"] == 0
    assert not list((tmp_path / "real").rglob("*.zip"))  # add does not cache it


@needs_ffmpeg
def test_a_wrong_archive_md5_writes_nothing(tmp_path, capsys):
    committed = make_committed(tmp_path)
    before = (committed / "manifest.json").read_text()
    assert run_midi(tmp_path, md5="0" * 32) == 1
    assert "G1" in capsys.readouterr().err
    assert (committed / "manifest.json").read_text() == before
    assert files(committed) == {"manifest.json"}
    assert not (tmp_path / "real").exists() or not files(tmp_path / "real")


@needs_ffmpeg
@pytest.mark.parametrize("member", ["../evil.wav", "/abs.wav", "C:/x.wav"])
def test_a_hostile_member_is_refused_even_in_a_hostile_archive(
    tmp_path, capsys, member
):
    committed = make_committed(tmp_path)
    assert run_midi(tmp_path, member=member) == 1
    assert "audio.member" in capsys.readouterr().err
    assert files(committed) == {"manifest.json"}
    assert not (tmp_path / "evil.wav").exists()


@needs_ffmpeg
def test_a_member_that_is_not_in_the_archive_is_refused(tmp_path, capsys):
    committed = make_committed(tmp_path)
    zipped, mid = _midi_setup(tmp_path)
    argv = [
        "--id", "G1", "--song", "S1", "--audio", str(zipped),
        "--member", "P3_music/audio/directinput/other.wav", "--midi", str(mid),
        "--cell", CELL, "--window", "0", "4", "--tier", "open", "--split", "dev",
        "--url", "https://example.org/z.zip",
        "--md5", hashlib.md5(zipped.read_bytes()).hexdigest(),
        "--license", "CC BY 4.0", "--attribution", "A", "--origin", "x",
        "--real-dir", str(tmp_path / "real"), "--committed-dir", str(committed),
    ]  # fmt: skip
    assert add.main(argv) == 1
    assert "G1" in capsys.readouterr().err
    assert files(committed) == {"manifest.json"}


@needs_ffmpeg
def test_a_midi_fret_out_of_range_is_refused_with_nothing_written(tmp_path, capsys):
    pytest.importorskip("mido")
    from test_real_midiimport import write_smf

    committed = make_committed(tmp_path)
    zipped, _ = _midi_setup(tmp_path)
    bad = write_smf(tmp_path / "bad.mid", {"E": [(0, 480, 90)]})
    assert run_midi(tmp_path) == 0  # control: the good file is accepted
    (committed / "annotations" / "G1.json").unlink()
    (committed / "manifest.json").write_text("[]")
    (tmp_path / "real" / "audio" / "G1.wav").unlink()
    argv = [
        "--id", "G1", "--song", "S1", "--audio", str(zipped), "--member", MEMBER,
        "--midi", str(bad), "--cell", CELL, "--window", "0", "4",
        "--tier", "open", "--split", "dev", "--url", "https://example.org/z.zip",
        "--md5", hashlib.md5(zipped.read_bytes()).hexdigest(),
        "--license", "CC BY 4.0", "--attribution", "A", "--origin", "x",
        "--real-dir", str(tmp_path / "real"), "--committed-dir", str(committed),
    ]  # fmt: skip
    assert add.main(argv) == 1
    assert "track E" in capsys.readouterr().err
    assert files(committed) == {"manifest.json"}


@pytest.mark.parametrize("tier", ["own", "local"])
def test_midi_and_member_are_refused_outside_open(tmp_path, capsys, tier):
    make_committed(tmp_path)
    for flag in ("--midi", "--member"):
        argv = ["--id", "T1", "--song", "S1", "--audio", "a", "--cell", CELL,
                "--window", "0", "4", "--tier", tier, "--split", "dev",
                "--real-dir", str(tmp_path / "real"),
                "--committed-dir", str(tmp_path / "committed")]  # fmt: skip
        argv += ["--annotation", "x", flag, "y"] if flag == "--member" else [flag, "y"]
        assert add.main(argv) == 1
        err = capsys.readouterr().err
        if tier == "own":
            assert f"{flag} is only for --tier open" in err
        else:
            assert "T1" in err and "not added" in err


def test_midi_is_exclusive_with_the_other_truth_sources(tmp_path):
    with pytest.raises(SystemExit):
        add.main(["--id", "E1", "--song", "S1", "--audio", "a", "--midi", "m",
                  "--jams", "j", "--cell", CELL, "--window", "0", "6",
                  "--tier", "open", "--split", "dev"])  # fmt: skip
