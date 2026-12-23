"""The real-song manifest: tiers, the split, and what a local row may carry."""

import json
import shutil
from pathlib import Path

import pytest
from guitarvis_eval.real.manifest import (
    ManifestError,
    annotation_path,
    audio_path,
    checked_root,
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


@pytest.mark.parametrize("key", ["id", "song", "pair"])
@pytest.mark.parametrize(
    "value", ["Artist - SECRET Title", "o1", "O1*", "ABC1", "O1234"]
)
def test_ids_songs_and_pairs_must_be_opaque_on_every_tier(tmp_path, key, value):
    for make in (open_row, local_row):
        row = make()
        row[key] = value
        with pytest.raises(ManifestError) as caught:
            load(tmp_path, [row])
        message = str(caught.value)
        assert value not in message and "SECRET" not in message
        assert key in message and "[A-Z]{1,2}" in message


@pytest.mark.parametrize(
    "key,value",
    [("instrument", "bass"), ("tone", "crunch"), ("source", "stem"),
     ("capture", "direct_in")],
)  # fmt: skip
def test_cell_values_come_from_the_grid(tmp_path, key, value):
    row = open_row()
    row["cell"][key] = value
    with pytest.raises(ManifestError, match=f"cell.{key}") as caught:
        load(tmp_path, [row])
    assert value not in str(caught.value)


@pytest.mark.parametrize(
    "window",
    [{"start": float("nan"), "end": 5.0}, {"start": 0.0, "end": float("inf")},
     {"start": True, "end": 5.0}],
)  # fmt: skip
def test_a_window_must_be_finite_numbers(tmp_path, window):
    row = open_row(window=window)
    with pytest.raises(ManifestError, match="window"):
        load(tmp_path, [row])


def test_audio_path_ignores_partial_cuts(tmp_path):
    rows = load(tmp_path, [open_row("O01")])
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "O01.part.wav").write_bytes(b"")
    (tmp_path / "audio" / ".O01.wav.part").write_bytes(b"")
    assert audio_path(rows[0], tmp_path) == tmp_path / "audio" / "O01.wav"
    assert not audio_path(rows[0], tmp_path).exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_a_root_inside_the_repo_needs_its_local_directory_ignored(tmp_path):
    from guitarvis_eval.real import manifest

    repo = manifest.REPO_ROOT
    # outside the repository: fine
    assert checked_root(tmp_path / "real") == tmp_path / "real"
    # inside, and eval/real/local/ is git-ignored: fine
    assert checked_root(repo / "eval" / "real") == repo / "eval" / "real"
    # inside, and nothing ignores <root>/local/: refused
    with pytest.raises(ManifestError, match="ignored") as caught:
        checked_root(repo / "realdata")
    assert "realdata" not in str(caught.value)


def test_a_root_inside_a_fake_repo_without_git_is_refused(tmp_path, monkeypatch):
    from guitarvis_eval.real import manifest

    monkeypatch.setattr(manifest, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(manifest.shutil, "which", lambda name: None)
    with pytest.raises(ManifestError):
        checked_root(tmp_path / "eval" / "real")
    assert checked_root(tmp_path.parent / "elsewhere") == tmp_path.parent / "elsewhere"


def test_an_audio_member_is_optional_and_loaded(tmp_path):
    row = open_row()
    assert load(tmp_path, [row])[0].audio.member is None
    row = open_row()
    row["audio"]["member"] = "P3_music/audio/directinput/take_01.wav"
    assert load(tmp_path, [row])[0].audio.member == (
        "P3_music/audio/directinput/take_01.wav"
    )


@pytest.mark.parametrize(
    "member",
    ["../x.wav", "a/../x.wav", "/x.wav", "\\x.wav", "a\\..\\x.wav", "C:/x.wav",
     "C:x.wav", "a\0b.wav", "", "a//b.wav", "./a.wav", 5, None],
)  # fmt: skip
def test_an_unsafe_audio_member_is_refused(tmp_path, member):
    row = open_row()
    row["audio"]["member"] = member
    with pytest.raises(ManifestError, match=r"O01.*audio\.member"):
        load(tmp_path, [row])
