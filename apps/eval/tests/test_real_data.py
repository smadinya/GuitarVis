"""`make real-data`: fetch open audio over file://, verify, cut."""

import json
from pathlib import Path

import pytest
from guitarvis_eval.download import md5_of
from guitarvis_eval.real import data
from guitarvis_eval.real.manifest import audio_path, load_manifest
from real_fixtures import cell, duration, make_committed, needs_ffmpeg, write_wav


def open_row(url: str, md5: str, rid="O1") -> dict:
    return {"id": rid, "song": "S1", "tier": "open", "split": "dev", "cell": cell(),
            "window": {"start": 1.0, "end": 4.0},
            "audio": {"url": url, "md5": md5, "license": "CC0", "attribution": "me"}}  # fmt: skip  # noqa: E501


def run(tmp_path: Path) -> int:
    return data.main(["--real-dir", str(tmp_path / "real"),
                      "--committed-dir", str(tmp_path / "committed")])  # fmt: skip


@needs_ffmpeg
def test_data_fetches_verifies_and_cuts_the_window(tmp_path):
    src = tmp_path / "remote" / "a.wav"
    write_wav(src, 8.0)
    make_committed(tmp_path, [open_row(src.as_uri(), md5_of(src))])
    assert run(tmp_path) == 0
    out = tmp_path / "real" / "audio" / "O1.wav"
    assert abs(duration(out) - 3.0) < 0.05
    assert (tmp_path / "real" / "source" / "O1.wav").is_file()
    src.unlink()  # the cached source and the cut mean a rerun needs no download
    assert run(tmp_path) == 0


@needs_ffmpeg
def test_data_refuses_a_checksum_mismatch(tmp_path, capsys):
    src = tmp_path / "remote" / "a.wav"
    write_wav(src, 8.0)
    make_committed(tmp_path, [open_row(src.as_uri(), "0" * 32)])
    assert run(tmp_path) == 1
    assert "O1" in capsys.readouterr().err
    assert not (tmp_path / "real" / "audio").exists() or not list(
        (tmp_path / "real" / "audio").iterdir()
    )
    assert not list((tmp_path / "real" / "source").glob("O1.wav"))


def test_data_lists_missing_local_audio_by_id_only(tmp_path, capsys):
    rows = [
        {"id": "L1", "song": "S2", "tier": "local", "split": "heldout", "cell": cell()},
        {"id": "D1", "song": "S3", "tier": "own", "split": "dev", "cell": cell(),
         "window": {"start": 0.0, "end": 3.0}},
    ]  # fmt: skip
    make_committed(tmp_path, rows)
    assert run(tmp_path) == 0
    out = capsys.readouterr().out
    assert "L1" in out and "D1" in out
    assert "S2" not in out and "heldout" not in out
    # present audio is not listed
    write_wav(tmp_path / "real" / "audio" / "L1.wav", 1.0)
    run(tmp_path)
    assert "L1" not in capsys.readouterr().out
    assert json.loads((tmp_path / "committed" / "manifest.json").read_text()) == rows


@needs_ffmpeg
def test_data_refuses_a_source_shorter_than_the_window(tmp_path, capsys):
    src = tmp_path / "remote" / "a.wav"
    write_wav(src, 2.0)  # the window is 1-4 s
    make_committed(tmp_path, [open_row(src.as_uri(), md5_of(src))])
    assert run(tmp_path) == 1
    assert "O1" in capsys.readouterr().err
    assert not (tmp_path / "real" / "audio" / "O1.wav").exists()


@needs_ffmpeg
def test_data_recuts_when_only_partial_files_are_left(tmp_path):
    src = tmp_path / "remote" / "a.wav"
    write_wav(src, 8.0)
    make_committed(tmp_path, [open_row(src.as_uri(), md5_of(src))])
    audio = tmp_path / "real" / "audio"
    audio.mkdir(parents=True)
    (audio / "O1.part.wav").write_bytes(b"stale")
    (audio / ".O1.wav.part").write_bytes(b"stale")
    assert run(tmp_path) == 0
    assert abs(duration(audio / "O1.wav") - 3.0) < 0.05


def test_an_interrupted_cut_leaves_nothing_the_runner_would_pick_up(
    tmp_path, monkeypatch
):
    out = tmp_path / "real" / "audio" / "O1.wav"

    def interrupted(argv, **kwargs):
        Path(argv[-1]).write_bytes(b"half a file")
        raise KeyboardInterrupt

    monkeypatch.setattr(data.subprocess, "run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        data.cut_window(tmp_path / "source.wav", 0.0, 1.0, out)
    row = load_manifest_rows(tmp_path)[0]
    assert not audio_path(row, tmp_path / "real").is_file()
    assert list(out.parent.iterdir()) == []


def load_manifest_rows(tmp_path: Path):
    committed = make_committed(tmp_path, [open_row("file:///x.wav", "ab")])
    return load_manifest(committed / "manifest.json")
