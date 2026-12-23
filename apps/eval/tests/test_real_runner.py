"""`--dataset real`: separation first for full mixes, skips, redaction, names."""

import json
from pathlib import Path

import pytest
from guitarvis_core.contracts import (
    NoteEvent,
    SeparationResult,
    StructureResult,
)
from guitarvis_core.tabdoc import Timing
from guitarvis_eval.__main__ import main
from guitarvis_eval.dataset import Excerpt, TruthNote
from guitarvis_eval.metrics import NoteCounts, Tally
from guitarvis_eval.real.manifest import load_manifest
from guitarvis_eval.real.results import group_by_tier, redact, separation_gaps
from guitarvis_eval.real.run import RealSetError, load_items, score_items
from guitarvis_eval.runner import ExcerptScore, score_full
from guitarvis_worker.stages.fretboard import ViterbiFretboardMapper

STANDARD = ["E2", "A2", "D3", "G3", "B3", "E4"]
TITLE = "Some Commercial Title"


def cell(source):
    return {
        "instrument": "electric",
        "tone": "clean",
        "source": source,
        "capture": "studio",
    }


def passed(offset=0.0, ok=True):
    return {"score": 0.9 if ok else 0.1, "offset_s": offset, "drift_s": 0.0,
            "passed": ok, "threshold": 0.65}  # fmt: skip


def build(tmp_path: Path, *, audio: tuple[str, ...] = (), aligned: bool = True):
    """O1 (open, solo), O2 (open, full mix, paired to O1), L1 (local, full mix).
    Every row has passed the alignment gate with offset 0 unless `aligned` is
    False. Returns (committed dir, real root)."""
    committed, root = tmp_path / "committed", tmp_path / "real"
    (committed / "annotations").mkdir(parents=True)
    (root / "local" / "annotations").mkdir(parents=True)
    (root / "audio").mkdir()
    window = {"start": 0.0, "end": 10.0}
    audio_meta = {"url": "https://x.test/a", "md5": "ab", "license": "CC0",
                  "attribution": "me"}  # fmt: skip
    rows = [
        {"id": "O1", "song": "S1", "tier": "open", "split": "heldout",
         "cell": cell("solo"), "window": window, "audio": audio_meta},
        {"id": "O2", "song": "S1", "tier": "open", "split": "heldout", "pair": "O1",
         "cell": cell("full_mix"), "window": window, "audio": audio_meta},
        {"id": "L1", "song": "S2", "tier": "local", "split": "heldout",
         "cell": cell("full_mix")},
        {"id": "D1", "song": "S3", "tier": "own", "split": "dev",
         "cell": cell("solo"), "window": window},
    ]  # fmt: skip
    if aligned:
        for row in rows:
            if row["tier"] != "local":
                row["truth"] = {"alignment": passed()}
        (root / "local" / "alignment.json").write_text(json.dumps({"L1": passed()}))
    (committed / "manifest.json").write_text(json.dumps(rows))
    truth = json.dumps(
        {
            "tuning": STANDARD,
            "notes": [
                {"onset": 1.0, "duration": 0.5, "midi": 40, "string": 0, "fret": 0}
            ],
        }
    )
    for name in ("O1", "O2", "D1"):
        (committed / "annotations" / f"{name}.json").write_text(truth)
    (root / "local" / "annotations" / "L1.json").write_text(truth)
    (root / "local" / "index.json").write_text(
        json.dumps({"L1": {"title": TITLE, "artist": "X", "window": [5.0, 15.0]}})
    )
    for name in audio:
        (root / "audio" / f"{name}.wav").write_bytes(b"")
    return committed, root


class FakeTranscriber:
    def __init__(self):
        self.seen: list[Path] = []

    def transcribe(self, stem_path):
        self.seen.append(stem_path)
        return [NoteEvent(onset=1.0, duration=0.5, midi=40, confidence=0.9)]


class FakeAnalyzer:
    def __init__(self):
        self.seen: list[tuple[Path, Path]] = []

    def analyze(self, stem_path, mix_path):
        self.seen.append((stem_path, mix_path))
        return StructureResult(
            timing=Timing(),
            chords=[],
            sections=[],
        )


class FakeSeparator:
    def __init__(self, stem):
        self.stem = stem
        self.calls = 0

    def isolate(self, audio_path, *, progress=None):
        self.calls += 1
        return SeparationResult(stem_path=self.stem)


def excerpt():
    return Excerpt(
        name="X",
        player="X",
        style="s",
        duration=10.0,
        notes=[TruthNote(onset=1.0, duration=0.5, midi=40, string=0)],
        chords=[],
    )


def test_a_separator_feeds_the_transcriber_its_stem(tmp_path):
    pytest.importorskip("mir_eval")  # eval-full extra
    transcriber, analyzer = FakeTranscriber(), FakeAnalyzer()
    mix, stem = tmp_path / "mix.wav", tmp_path / "stem.wav"
    score_full(
        excerpt(),
        mix,
        transcriber=transcriber,
        analyzer=analyzer,
        mapper=ViterbiFretboardMapper(),
        separator=FakeSeparator(stem),
    )
    assert transcriber.seen == [stem]
    assert analyzer.seen == [(stem, mix)]


def test_without_a_separator_guitarset_behaves_as_before(tmp_path):
    pytest.importorskip("mir_eval")  # eval-full extra
    transcriber, analyzer = FakeTranscriber(), FakeAnalyzer()
    mix = tmp_path / "mix.wav"
    score_full(
        excerpt(),
        mix,
        transcriber=transcriber,
        analyzer=analyzer,
        mapper=ViterbiFretboardMapper(),
    )
    assert transcriber.seen == [mix]
    assert analyzer.seen == [(mix, mix)]


def test_only_full_mix_rows_are_separated(tmp_path):
    pytest.importorskip("mir_eval")  # eval-full extra
    committed, root = build(tmp_path, audio=("O1", "O2", "L1"))
    items, skipped = load_items("heldout", root=root, committed=committed, full=True)
    transcriber, separator = FakeTranscriber(), FakeSeparator(tmp_path / "stem.wav")
    score_items(
        items,
        full=True,
        mapper=ViterbiFretboardMapper(),
        transcriber=transcriber,
        analyzer=None,
        separator=separator,
    )
    assert skipped == []
    assert separator.calls == 2  # O2 and L1, not the solo O1
    assert transcriber.seen[0].name == "O1.wav"


def test_missing_local_audio_is_skipped_and_listed(tmp_path):
    committed, root = build(tmp_path, audio=("O1", "O2"))
    items, skipped = load_items("heldout", root=root, committed=committed, full=True)
    assert skipped == ["L1"]
    assert [i.row.id for i in items] == ["O1", "O2"]


def test_missing_open_audio_is_an_error_before_any_transcription(tmp_path, capsys):
    committed, root = build(tmp_path, audio=("L1",))
    with pytest.raises(RealSetError, match="O1, O2"):
        load_items("heldout", root=root, committed=committed, full=True)
    code = main(
        ["--dataset", "real", "--full", "--data-dir", str(root),
         "--committed-dir", str(committed), "--out", str(tmp_path / "out")]
    )  # fmt: skip
    assert code == 1
    assert "O1, O2" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_oracle_mode_needs_no_audio_and_local_window_comes_from_the_index(tmp_path):
    committed, root = build(tmp_path)
    items, skipped = load_items("heldout", root=root, committed=committed, full=False)
    assert skipped == []
    assert {i.row.id: i.excerpt.duration for i in items} == {
        "O1": 10.0,
        "O2": 10.0,
        "L1": 10.0,
    }


def score(name, f1_counts=None):
    return ExcerptScore(
        name=name,
        style="s",
        strings=Tally(1, 1),
        notes=NoteCounts(*f1_counts) if f1_counts else None,
    )


def rows_of(tmp_path):
    committed, _ = build(tmp_path)
    return load_manifest(committed / "manifest.json")


def test_local_rows_in_results_carry_only_id_and_numbers(tmp_path):
    committed, root = build(tmp_path)
    out = tmp_path / "out"
    code = main(
        ["--dataset", "real", "--data-dir", str(root),
         "--committed-dir", str(committed), "--out", str(out)]
    )  # fmt: skip
    assert code == 0
    text = next(out.glob("*.json")).read_text()
    payload = json.loads(text)
    for forbidden in (TITLE, str(root), "index.json", "annotations/L1"):
        assert forbidden not in text
    local = [e for e in payload["excerpts"] if e["id"] == "L1"]
    assert len(local) == 1
    assert "name" not in local[0] and "style" not in local[0]
    assert all(
        not isinstance(v, str) for k, v in local[0].items() if k not in {"id", "tier"}
    )


def test_redact_keeps_open_rows_whole(tmp_path):
    rows = {r.id: r for r in rows_of(tmp_path)}
    kept = redact({"name": "O1", "style": "a/b", "excerpts": 1}, rows["O1"])
    assert kept["name"] == "O1" and kept["style"] == "a/b"
    assert redact({"name": "L1", "style": "a/b", "excerpts": 1}, rows["L1"]) == {
        "id": "L1",
        "tier": "local",
        "excerpts": 1,
    }


def test_empty_tier_reads_not_measured(tmp_path):
    rows = rows_of(tmp_path)
    groups = group_by_tier([score("O1")], rows)
    assert set(groups) == {"open"}
    assert groups.get("local") is None


def test_separation_gap_needs_both_scores(tmp_path):
    rows = rows_of(tmp_path)
    both = [score("O1", (8, 10, 10)), score("O2", (5, 10, 10))]
    (gap,) = separation_gaps(both, rows)
    assert gap["id"] == "O2" and gap["pair"] == "O1"
    assert gap["note_f1_gap"] == pytest.approx(-0.3)
    assert separation_gaps([score("O2", (5, 10, 10))], rows) == []
    assert separation_gaps([score("O1", (8, 10, 10)), score("O2")], rows) == []


def test_results_name_carries_the_dataset(tmp_path):
    committed, root = build(tmp_path)
    out = tmp_path / "out"
    main(
        ["--dataset", "real", "--data-dir", str(root),
         "--committed-dir", str(committed), "--out", str(out)]
    )  # fmt: skip
    (written,) = out.glob("*.json")
    assert "-real-oracle-heldout" in written.name
    payload = json.loads(written.read_text())
    assert payload["dataset"] == "real" and payload["split"] == "heldout"
    assert payload["tiers"].keys() == {"open", "local"}  # no own row in heldout
    assert payload["skipped"] == []


def test_split_choices_per_dataset(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(["--dataset", "real", "--split", "test"])
    with pytest.raises(SystemExit):
        main(["--split", "heldout"])


def test_skipped_local_ids_are_named_when_nothing_is_left_to_score(tmp_path, capsys):
    committed, root = build(tmp_path)
    rows = [r for r in json.loads((committed / "manifest.json").read_text())
            if r["id"] == "L1"]  # fmt: skip
    (committed / "manifest.json").write_text(json.dumps(rows))
    code = main(
        ["--dataset", "real", "--full", "--data-dir", str(root),
         "--committed-dir", str(committed), "--out", str(tmp_path / "out")]
    )  # fmt: skip
    err = capsys.readouterr().err
    assert code == 1
    assert "excerpts to score" in err
    assert "L1" in err and TITLE not in err


def test_an_empty_manifest_loads_and_scoring_it_fails_clearly(tmp_path, capsys):
    (tmp_path / "manifest.json").write_text("[]")
    assert load_manifest(tmp_path / "manifest.json") == []
    code = main(
        ["--dataset", "real", "--committed-dir", str(tmp_path),
         "--data-dir", str(tmp_path), "--out", str(tmp_path)]
    )  # fmt: skip
    assert code == 1
    assert "no heldout excerpts to score" in capsys.readouterr().err


def set_alignment(committed: Path, rid: str, alignment) -> None:
    path = committed / "manifest.json"
    rows = json.loads(path.read_text())
    for row in rows:
        if row["id"] == rid:
            row["truth"] = {"alignment": alignment} if alignment else {}
    path.write_text(json.dumps(rows))


def onsets_of(items):
    return {i.row.id: [n.onset for n in i.excerpt.notes] for i in items}


def test_full_mode_adds_the_recorded_offset_to_the_truth(tmp_path):
    # align.py: offset_s is what to add to the annotation's times to meet the
    # audio. Truth onsets are 1.0 s.
    committed, root = build(tmp_path, audio=("O1", "O2", "L1"))
    set_alignment(committed, "O1", passed(offset=0.3))
    set_alignment(committed, "O2", passed(offset=-0.25))
    (root / "local" / "alignment.json").write_text(json.dumps({"L1": passed(0.5)}))
    items, _ = load_items("heldout", root=root, committed=committed, full=True)
    got = onsets_of(items)
    assert got["O1"] == [pytest.approx(1.3)]
    assert got["O2"] == [pytest.approx(0.75)]
    assert got["L1"] == [pytest.approx(1.5)]  # from local/alignment.json


def test_oracle_mode_ignores_alignment(tmp_path):
    committed, root = build(tmp_path)
    set_alignment(committed, "O1", passed(offset=0.3))
    set_alignment(committed, "O2", None)
    items, _ = load_items("heldout", root=root, committed=committed, full=False)
    assert onsets_of(items)["O1"] == [1.0]
    assert {i.row.id for i in items} == {"O1", "O2", "L1"}


def test_full_mode_refuses_rows_that_did_not_pass_the_gate(tmp_path, capsys):
    committed, root = build(tmp_path, audio=("O1", "O2", "L1"))
    set_alignment(committed, "O1", None)
    (root / "local" / "alignment.json").write_text(json.dumps({"L1": passed(ok=False)}))
    with pytest.raises(RealSetError, match="O1, L1") as caught:
        load_items("heldout", root=root, committed=committed, full=True)
    assert "O2" not in str(caught.value)
    set_alignment(committed, "O2", passed(ok=False))
    with pytest.raises(RealSetError, match="O1, O2, L1"):
        load_items("heldout", root=root, committed=committed, full=True)
    code = main(
        ["--dataset", "real", "--full", "--data-dir", str(root),
         "--committed-dir", str(committed), "--out", str(tmp_path / "out")]
    )  # fmt: skip
    assert code == 1
    assert "real-check" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_a_local_row_without_local_alignment_is_refused_in_full_mode(tmp_path):
    committed, root = build(tmp_path, audio=("O1", "O2", "L1"))
    (root / "local" / "alignment.json").unlink()
    with pytest.raises(RealSetError, match="L1"):
        load_items("heldout", root=root, committed=committed, full=True)


def test_a_local_annotation_error_prints_no_annotation_content(tmp_path, capsys):
    committed, root = build(tmp_path)
    (root / "local" / "annotations" / "L1.json").write_text(json.dumps({
        "tuning": STANDARD,
        "notes": [{"onset": 7.25, "duration": 0.625, "midi": 40, "string": 0,
                   "fret": 17}],
    }))  # fmt: skip
    code = main(
        ["--dataset", "real", "--data-dir", str(root),
         "--committed-dir", str(committed), "--out", str(tmp_path / "out")]
    )  # fmt: skip
    out = capsys.readouterr()
    assert code == 1
    assert "L1: annotation refused (AnnotationError)" in out.err
    for text in (out.out, out.err):
        for number in ("7.25", "0.625", "17", "40", "10.0", "E2", "MIDI"):
            assert number not in text
