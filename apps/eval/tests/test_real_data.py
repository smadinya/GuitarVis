"""`make real-data`: fetch open audio over file://, verify, cut."""

import json
from pathlib import Path

import pytest
from guitarvis_eval.download import md5_of
from guitarvis_eval.real import data
from guitarvis_eval.real.manifest import audio_path, load_manifest
from real_fixtures import (
    cell,
    duration,
    make_committed,
    needs_ffmpeg,
    write_wav,
    write_zip,
)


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


# --- archive members ---------------------------------------------------------

MEMBER_A = "P3_music/audio/directinput/take_01.wav"
MEMBER_B = "P3_music/audio/micamp/take_02.wav"


def archive_rows(url: str, md5: str, members=(MEMBER_A, MEMBER_B)) -> list[dict]:
    rows = []
    for i, member in enumerate(members, 1):
        row = open_row(url, md5, rid=f"O{i}")
        row["audio"]["member"] = member
        rows.append(row)
    return rows


@needs_ffmpeg
def test_two_rows_sharing_an_archive_download_it_once(tmp_path, monkeypatch):
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    write_wav(a, 8.0)
    write_wav(b, 8.0)
    zipped = tmp_path / "remote" / "P3_music.zip"
    write_zip(zipped, {MEMBER_A: a.read_bytes(), MEMBER_B: b.read_bytes(),
                       "P3_music/midi/midi_01.mid": b"x" * 5000})  # fmt: skip
    digest = md5_of(zipped)
    make_committed(tmp_path, archive_rows(zipped.as_uri(), digest))
    fetched: list[str] = []
    real_urlopen = data.urllib.request.urlopen

    def counting(url, *args, **kwargs):
        fetched.append(url)
        return real_urlopen(url, *args, **kwargs)

    monkeypatch.setattr(data.urllib.request, "urlopen", counting)
    assert run(tmp_path) == 0
    assert len(fetched) == 1
    for rid in ("O1", "O2"):
        assert abs(duration(tmp_path / "real" / "audio" / f"{rid}.wav") - 3.0) < 0.05
    source = tmp_path / "real" / "source"
    assert sorted(p.name for p in source.iterdir()) == [f"{digest}.zip"]
    zipped.unlink()  # the cached archive means a rerun after deleting a cut is offline
    (tmp_path / "real" / "audio" / "O1.wav").unlink()
    assert run(tmp_path) == 0
    assert len(fetched) == 1


@needs_ffmpeg
def test_a_wrong_archive_md5_is_refused_and_nothing_is_kept(tmp_path, capsys):
    a = tmp_path / "a.wav"
    write_wav(a, 8.0)
    zipped = tmp_path / "remote" / "z.zip"
    write_zip(zipped, {MEMBER_A: a.read_bytes()})
    make_committed(tmp_path, archive_rows(zipped.as_uri(), "0" * 32, (MEMBER_A,)))
    assert run(tmp_path) == 1
    assert "O1" in capsys.readouterr().err
    assert not list((tmp_path / "real" / "source").iterdir())


@needs_ffmpeg
def test_a_member_missing_from_the_archive_is_refused(tmp_path, capsys):
    zipped = tmp_path / "remote" / "z.zip"
    write_zip(zipped, {"other.wav": b"x"})
    make_committed(tmp_path, archive_rows(zipped.as_uri(), md5_of(zipped), (MEMBER_A,)))
    assert run(tmp_path) == 1
    assert "O1" in capsys.readouterr().err
    assert not (tmp_path / "real" / "audio" / "O1.wav").exists()


def test_a_zip_slip_member_name_is_refused_by_the_manifest(tmp_path):
    zipped = tmp_path / "remote" / "z.zip"
    write_zip(zipped, {"../evil.wav": b"x"})
    make_committed(
        tmp_path, archive_rows(zipped.as_uri(), md5_of(zipped), ("../evil.wav",))
    )
    assert run(tmp_path) == 2
    assert not (tmp_path / "evil.wav").exists()


@pytest.mark.parametrize("name", ["../evil.wav", "/abs.wav", "C:/x.wav"])
def test_extract_member_refuses_a_hostile_name_and_never_writes_it(tmp_path, name):
    zipped = tmp_path / "z.zip"
    write_zip(zipped, {name: b"x"})
    dest = tmp_path / "out" / "m.part"
    with pytest.raises(OSError, match="member"):
        data.extract_member(zipped, name, dest)
    assert not dest.exists()
    assert not (tmp_path / "evil.wav").exists()
