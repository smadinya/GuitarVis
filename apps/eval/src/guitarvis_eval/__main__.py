"""Entry point for `make eval`.

Deliberately outside `make check`. If you find yourself wiring this into CI,
read the module docstring in __init__.py first.
"""

import argparse
import sys
from pathlib import Path

from guitarvis_worker.stages.fretboard import ViterbiFretboardMapper
from guitarvis_worker.stages.transcription import TranscriptionSettings

from guitarvis_eval.baseline import LowestFretMapper
from guitarvis_eval.calibration import (
    FULL_PRECISION,
    HIDE_PRECISION,
    MIN_BAND_CHORD_FRAMES,
    MIN_BAND_NOTES,
    ConfidenceBands,
    threshold,
)
from guitarvis_eval.dataset import (
    DatasetMissing,
    data_dir,
    excerpt_paths,
    mic_audio_path,
    read_jams,
)
from guitarvis_eval.results import RESULTS_DIR, write_results
from guitarvis_eval.runner import (
    ExcerptScore,
    score_full,
    score_oracle,
    score_to_dict,
    summarize,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m guitarvis_eval",
        description="GuitarSet evaluation. Measured, never gated.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="run transcription and structure on the audio too "
        "(needs `uv sync --extra eval-full` and `make eval-data ARGS=--audio`)",
    )
    parser.add_argument(
        "--split",
        choices=("test", "dev"),
        default="test",
        help="test is player 05 and is what gets committed; dev is players "
        "00-04, for tuning MapperCosts (default: test)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="GuitarSet root (default: $GUITARSET_DIR, else the eval-data cache)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=RESULTS_DIR,
        help="where the results file goes (default: eval/results/)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = args.data_dir or data_dir()

    try:
        paths = excerpt_paths(root, args.split)
    except DatasetMissing as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    mapper = ViterbiFretboardMapper()
    mode = "full" if args.full else "oracle"
    scores: list[ExcerptScore] = []
    transcription: TranscriptionSettings | None = None

    if args.full:
        # Check every file before transcribing any: a missing one found at
        # excerpt 40 would throw away minutes of work. This needs no ML stack,
        # so it runs first.
        excerpts = [read_jams(path) for path in paths]
        missing = [
            audio
            for audio in (mic_audio_path(root, excerpt) for excerpt in excerpts)
            if not audio.is_file()
        ]
        if missing:
            print(
                f"error: {len(missing)} audio file(s) missing, first {missing[0]}. "
                "Run `make eval-data ARGS=--audio`.",
                file=sys.stderr,
            )
            return 1
        try:
            import mir_eval  # noqa: F401  (fail now, not after minutes of audio)
            from guitarvis_worker.stages.structure import LibrosaStructureAnalyzer
            from guitarvis_worker.stages.transcription import BasicPitchTranscriber
        except ImportError as error:
            print(
                f"error: full mode needs the ML stack ({error}). "
                "Run `uv sync --extra eval-full`.",
                file=sys.stderr,
            )
            return 1
        transcriber = BasicPitchTranscriber()
        transcription = transcriber.settings
        analyzer = LibrosaStructureAnalyzer()
        for index, excerpt in enumerate(excerpts, 1):
            audio = mic_audio_path(root, excerpt)
            print(f"[{index}/{len(excerpts)}] {excerpt.name}", file=sys.stderr)
            scores.append(
                score_full(
                    excerpt,
                    audio,
                    transcriber=transcriber,
                    analyzer=analyzer,
                    mapper=mapper,
                )
            )
    else:
        baseline = LowestFretMapper()
        scores = [score_oracle(read_jams(path), mapper, baseline) for path in paths]

    summary = summarize(scores)
    written = write_results(
        mode=mode,
        split=args.split,
        costs=mapper.costs,
        summary=summary,
        excerpts=[score_to_dict(score) for score in scores],
        out_dir=args.out,
        transcription=transcription,
    )
    _print_table(summary)
    if args.full:
        bands = [s.confidence for s in scores if s.confidence is not None]
        chords = [s.chord_confidence for s in scores if s.chord_confidence]
        _print_thresholds(sum(bands, ConfidenceBands()), sum(chords, ConfidenceBands()))
    print(f"wrote {written}", file=sys.stderr)
    return 0


def _print_table(summary: dict[str, object]) -> None:
    rows = (
        ("string", "string accuracy"),
        ("baseline_string", "baseline string accuracy"),
        ("chord", "chord accuracy"),
    )
    overlap_rows = (
        ("overlaps", "same-string overlaps /1000"),
        ("baseline_overlaps", "baseline overlaps /1000"),
    )
    for group, totals in summary.items():
        assert isinstance(totals, dict)
        print(f"{group} ({totals['excerpts']} excerpts)")
        note = totals.get("note")
        if isinstance(note, dict):
            print(f"  {'note F1':<26} {_percent(note['f1'])}")
        for key, label in rows:
            tally = totals.get(key)
            if isinstance(tally, dict):
                print(f"  {label:<26} {_percent(tally['rate'])}")
        for key, label in overlap_rows:
            overlaps = totals.get(key)
            if isinstance(overlaps, dict):
                print(f"  {label:<26} {_per_thousand(overlaps['per_1000'])}")
        _print_strumming(totals.get("strumming"))
        _print_bands(
            totals.get("precision_by_confidence"), ("confidence", "notes", "matched")
        )
        _print_bands(
            totals.get("chord_precision_by_confidence"),
            ("chord conf", "frames", "correct"),
        )


def _print_strumming(strumming: object) -> None:
    if not isinstance(strumming, dict):
        return
    switches, pitch = strumming["switches"], strumming["drawn_pitch"]
    rows = (
        ("held string accuracy", _percent(strumming["held_string"]["rate"])),
        (
            "voicing switches",
            f"{switches['before']} → {switches['after']} of {switches['repeated']}",
        ),
        ("drawn-pitch F1", f"{_f1(pitch['own_f1'])} → {_f1(pitch['drawn_f1'])}"),
        ("chord changes caught", _percent(strumming["chord_changes"]["rate"])),
        ("time marked strummed", _percent(strumming["strummed"]["share"])),
    )
    for label, value in rows:
        print(f"  {label:<26} {value}")


def _print_bands(bands: object, header: tuple[str, str, str]) -> None:
    if not isinstance(bands, dict):
        return
    band, counted, right = header
    print(f"  {band:<12}{counted:>8}{right:>9}{'precision':>11}")
    for lower, band in bands.items():
        assert isinstance(band, dict)
        print(
            f"  {lower:<12}{band['estimated']:>8}{band['matched']:>9}"
            f"{_percent(band['precision']):>11}"
        )


def _print_thresholds(notes: ConfidenceBands, chords: ConfidenceBands) -> None:
    """The calibration rule from spec 006, over every excerpt: for notes, and
    for the chords, whose confidence is a different measure."""
    rows = (
        ("HIDE", notes, HIDE_PRECISION, MIN_BAND_NOTES),
        ("FULL", notes, FULL_PRECISION, MIN_BAND_NOTES),
        ("CHORD_HIDE", chords, HIDE_PRECISION, MIN_BAND_CHORD_FRAMES),
        ("CHORD_FULL", chords, FULL_PRECISION, MIN_BAND_CHORD_FRAMES),
    )
    print(
        f"confidence thresholds (bands of {MIN_BAND_NOTES}+ notes, "
        f"or {MIN_BAND_CHORD_FRAMES}+ chord frames)"
    )
    for name, bands, precision, minimum in rows:
        value = threshold(bands, precision, minimum)
        shown = "not supported" if value is None else f"{value:.1f}"
        label = f"{name} (precision ≥ {precision:.1f})"
        print(f"  {label:<30} {shown}")


def _f1(value: object) -> str:
    return f"{value:.3f}" if isinstance(value, float) else "—"


def _per_thousand(value: object) -> str:
    return f"{value:6.1f}" if isinstance(value, float) else "     —"


def _percent(value: object) -> str:
    return f"{value:6.1%}" if isinstance(value, float) else "     —"


if __name__ == "__main__":
    raise SystemExit(main())
