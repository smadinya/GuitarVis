"""`make real-add`: own and local takes. Audio is a generated wav."""

import json
from pathlib import Path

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
    committed = make_committed(tmp_path, [{"id": "X", "song": "S0", "tier": "own",
        "split": "dev", "cell": cell(), "window": {"start": 0.0, "end": 3.0}}])  # fmt: skip  # noqa: E501
    assert run(tmp_path) == 0
    wav = tmp_path / "real" / "audio" / "T1.wav"
    assert abs(duration(wav) - 4.0) < 0.05  # the window, not the whole source
    assert (committed / "annotations" / "T1.json").is_file()
    rows = json.loads((committed / "manifest.json").read_text())
    assert [r["id"] for r in rows] == ["X", "T1"]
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
    assert run(tmp_path, id="A", split="dev") == 0
    assert run(tmp_path, id="B", split="heldout") == 1
    assert [r["id"] for r in json.loads((committed / "manifest.json").read_text())] == [
        "A"
    ]
    assert not (tmp_path / "real" / "audio" / "B.wav").exists()
