"""`make real-check`: what it writes, where, and what it prints.

`align` is stubbed: these tests need no audio, no librosa, and run in
`make check`.
"""

import json
from pathlib import Path

import pytest
from guitarvis_eval.real import check
from guitarvis_eval.real.align import ALIGNMENT_PASS, Alignment

STANDARD = ["E2", "A2", "D3", "G3", "B3", "E4"]
TITLE = "Some Commercial Title"


def cell():
    return {"instrument": "acoustic", "tone": "clean", "source": "solo",
            "capture": "studio"}  # fmt: skip


def build(tmp_path: Path) -> tuple[Path, Path]:
    """O1 open, D1 own, L1 local; every row has truth and audio."""
    committed, root = tmp_path / "committed", tmp_path / "real"
    (committed / "annotations").mkdir(parents=True)
    (root / "local" / "annotations").mkdir(parents=True)
    (root / "audio").mkdir()
    window = {"start": 0.0, "end": 10.0}
    audio = {"url": "https://x.test/a", "md5": "ab", "license": "CC0",
             "attribution": "me"}  # fmt: skip
    rows = [
        {"id": "O1", "song": "S1", "tier": "open", "split": "heldout",
         "cell": cell(), "window": window, "audio": audio,
         "truth": {"source": "a tab"}},
        {"id": "D1", "song": "S3", "tier": "own", "split": "dev",
         "cell": cell(), "window": window},
        {"id": "L1", "song": "S2", "tier": "local", "split": "heldout",
         "cell": cell()},
    ]  # fmt: skip
    (committed / "manifest.json").write_text(json.dumps(rows, indent=2))
    truth = json.dumps(
        {
            "tuning": STANDARD,
            "notes": [
                {"onset": 1.0, "duration": 0.5, "midi": 40, "string": 0, "fret": 0}
            ],
        }
    )
    for name in ("O1", "D1"):
        (committed / "annotations" / f"{name}.json").write_text(truth)
    (root / "local" / "annotations" / "L1.json").write_text(truth)
    (root / "local" / "index.json").write_text(
        json.dumps({"L1": {"title": TITLE, "window": [5.0, 15.0]}})
    )
    for name in ("O1", "D1", "L1"):
        (root / "audio" / f"{name}.wav").write_bytes(b"")
    return committed, root


def stub(monkeypatch, scores: dict[str, float]) -> list[Path]:
    seen: list[Path] = []

    def fake_align(notes, audio):
        seen.append(audio)
        score = scores[audio.stem]
        return Alignment(score=score, offset_s=0.1, drift_s=-0.02,
                         passed=score >= ALIGNMENT_PASS)  # fmt: skip

    monkeypatch.setattr(check, "align", fake_align)
    return seen


def run(committed: Path, root: Path) -> int:
    return check.main(["--committed-dir", str(committed), "--real-dir", str(root)])


def test_results_land_in_the_committed_manifest(tmp_path, monkeypatch):
    committed, root = build(tmp_path)
    seen = stub(monkeypatch, {"O1": 0.9, "D1": 0.8, "L1": 0.95})
    assert run(committed, root) == 0
    assert sorted(p.stem for p in seen) == ["D1", "L1", "O1"]
    rows = {r["id"]: r for r in json.loads((committed / "manifest.json").read_text())}
    assert rows["O1"]["truth"] == {
        "source": "a tab",
        "alignment": {"score": 0.9, "offset_s": 0.1, "drift_s": -0.02,
                      "passed": True, "threshold": ALIGNMENT_PASS},
    }  # fmt: skip
    assert rows["D1"]["truth"]["alignment"]["score"] == 0.8


def test_a_local_row_writes_nothing_committed(tmp_path, monkeypatch):
    committed, root = build(tmp_path)
    before = json.loads((committed / "manifest.json").read_text())
    stub(monkeypatch, {"O1": 0.9, "D1": 0.8, "L1": 0.95})
    run(committed, root)
    after = json.loads((committed / "manifest.json").read_text())
    local_before = next(r for r in before if r["id"] == "L1")
    assert next(r for r in after if r["id"] == "L1") == local_before
    local = json.loads((root / "local" / "alignment.json").read_text())
    assert local == {
        "L1": {"score": 0.95, "offset_s": 0.1, "drift_s": -0.02, "passed": True,
               "threshold": ALIGNMENT_PASS},
    }  # fmt: skip
    assert TITLE not in (committed / "manifest.json").read_text()


def test_failures_are_printed_by_id_and_fail_the_command(tmp_path, monkeypatch, capsys):
    committed, root = build(tmp_path)
    stub(monkeypatch, {"O1": 0.9, "D1": 0.1, "L1": 0.0})
    assert run(committed, root) == 1
    out = capsys.readouterr()
    text = out.out + out.err
    assert "D1" in text and "L1" in text
    assert TITLE not in text
    rows = {r["id"]: r for r in json.loads((committed / "manifest.json").read_text())}
    assert rows["D1"]["truth"]["alignment"]["passed"] is False


def test_missing_audio_is_reported_and_not_written(tmp_path, monkeypatch, capsys):
    committed, root = build(tmp_path)
    (root / "audio" / "D1.wav").unlink()
    stub(monkeypatch, {"O1": 0.9, "L1": 0.9})
    assert run(committed, root) == 1
    assert "D1" in capsys.readouterr().err
    rows = {r["id"]: r for r in json.loads((committed / "manifest.json").read_text())}
    assert rows["D1"].get("truth") is None


def test_a_broken_manifest_is_an_error(tmp_path, monkeypatch, capsys):
    committed, root = build(tmp_path)
    (committed / "manifest.json").write_text("{}")
    stub(monkeypatch, {})
    assert run(committed, root) == 2
    assert "error" in capsys.readouterr().err


@pytest.mark.parametrize("target", ["real-check"])
def test_the_makefile_keeps_it_out_of_check(target):
    makefile = (Path(__file__).resolve().parents[3] / "Makefile").read_text()
    assert f"\n{target}:" in makefile
    check_line = next(
        line for line in makefile.splitlines() if line.startswith("check:")
    )
    assert target not in check_line
