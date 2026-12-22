"""The real-song manifest: tiers, the split, and what a local row may carry."""

import json
from pathlib import Path

import pytest
from guitarvis_eval.real.manifest import (
    ManifestError,
    annotation_path,
    audio_path,
    load_manifest,
    real_dir,
    rows_for,
    tuning_rows,
)

CELL = {
    "instrument": "electric",
    "tone": "clean",
    "source": "solo",
    "capture": "studio",
}
AUDIO = {
    "url": "https://x.test/a.wav",
    "md5": "ab",
    "license": "CC0",
    "attribution": "me",
}


def open_row(id="O01", song="S01", split="dev", **extra):
    row = {
        "id": id,
        "song": song,
        "tier": "open",
        "split": split,
        "cell": dict(CELL),
        "window": {"start": 1.0, "end": 31.0},
        "audio": dict(AUDIO),
    }
    row.update(extra)
    return row


def local_row(id="L01", song="S09", split="dev", **extra):
    row = {"id": id, "song": song, "tier": "local", "split": split, "cell": dict(CELL)}
    row.update(extra)
    return row


def load(tmp_path: Path, rows: list[dict]):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(rows))
    return load_manifest(path)


def test_a_valid_manifest_loads(tmp_path):
    truth = {"origin": "x", "alignment": {"passed": True}}
    rows = load(tmp_path, [open_row(truth=truth), local_row()])
    assert rows[0].window == (1.0, 31.0)
    assert rows[0].audio is not None and rows[0].audio.license == "CC0"
    assert rows[0].truth == truth
    assert rows[1].window is None and rows[1].audio is None and rows[1].truth is None
    assert rows[0].cell.source == "solo"


def test_one_song_never_straddles_the_split(tmp_path):
    with pytest.raises(ManifestError, match="S01"):
        load(
            tmp_path, [open_row("O01", "S01", "dev"), open_row("O02", "S01", "heldout")]
        )


def test_a_pair_must_exist_and_be_solo(tmp_path):
    with pytest.raises(ManifestError, match="O01"):
        load(tmp_path, [open_row("O01", pair="O99")])
    mix = open_row("O02", "S02")
    mix["cell"] = {**CELL, "source": "full_mix"}
    with pytest.raises(ManifestError, match="solo"):
        load(tmp_path, [open_row("O01", pair="O02"), mix])
    assert load(tmp_path, [open_row("O01", pair="O02"), open_row("O02", "S02")])


@pytest.mark.parametrize("missing", ["url", "md5", "license", "attribution"])
def test_open_rows_need_url_md5_license_attribution(tmp_path, missing):
    row = open_row()
    del row["audio"][missing]
    with pytest.raises(ManifestError, match=missing):
        load(tmp_path, [row])


def test_open_and_own_rows_need_a_window(tmp_path):
    row = open_row()
    del row["window"]
    with pytest.raises(ManifestError, match="window"):
        load(tmp_path, [row])
    own = open_row("W01", "S05", tier="own")
    own["window"] = {"start": 5.0, "end": 5.0}
    with pytest.raises(ManifestError, match="window"):
        load(tmp_path, [own])


def test_an_own_row_needs_a_window_but_not_a_licence(tmp_path):
    own = open_row("W01", "S05", tier="own")
    del own["audio"]
    assert load(tmp_path, [own])[0].audio is None


@pytest.mark.parametrize(
    "extra",
    [
        {"audio": AUDIO},
        {"window": {"start": 1.0, "end": 31.0}},
        {"title": "SECRET-TITLE"},
        {"truth": {"origin": "SECRET-TAB"}},
    ],
)
def test_local_rows_carry_nothing_identifying(tmp_path, extra):
    with pytest.raises(ManifestError) as caught:
        load(tmp_path, [local_row(**extra)])
    message = str(caught.value)
    assert "L01" in message
    assert "SECRET" not in message and "x.test" not in message


def test_ids_are_unique(tmp_path):
    with pytest.raises(ManifestError, match="O01"):
        load(tmp_path, [open_row("O01"), open_row("O01")])


def test_tuning_rows_exclude_heldout(tmp_path):
    rows = load(
        tmp_path,
        [open_row("O01", "S01", "dev"), open_row("O02", "S02", "heldout")],
    )
    assert [r.id for r in tuning_rows(rows)] == ["O01"]
    assert [r.id for r in rows_for(rows, "heldout")] == ["O02"]


def test_annotation_path_puts_local_under_the_local_directory(tmp_path):
    rows = load(tmp_path, [open_row("O01"), local_row("L01")])
    committed, local = tmp_path / "c", tmp_path / "l"
    assert annotation_path(rows[0], committed, local) == committed / "O01.json"
    assert annotation_path(rows[1], committed, local) == local / "L01.json"


def test_audio_path_finds_the_file_or_defaults_to_wav(tmp_path):
    rows = load(tmp_path, [open_row("O01")])
    assert audio_path(rows[0], tmp_path) == tmp_path / "audio" / "O01.wav"
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "O01.mp3").write_bytes(b"")
    assert audio_path(rows[0], tmp_path) == tmp_path / "audio" / "O01.mp3"


def test_real_dir_honours_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("GUITARVIS_REAL_DIR", str(tmp_path))
    assert real_dir() == tmp_path
    monkeypatch.delenv("GUITARVIS_REAL_DIR")
    assert real_dir() == Path.home() / ".cache" / "guitarvis" / "real"
