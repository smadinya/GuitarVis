"""Entry point for `make eval`.

Deliberately outside `make check`. If you find yourself wiring this into CI,
read the module docstring in __init__.py first.
"""

import argparse
import sys
import tempfile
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
from guitarvis_eval.real.annotation import AnnotationError
from guitarvis_eval.real.manifest import ManifestError, resolve_root
from guitarvis_eval.real.results import group_by_tier, redact, separation_gaps
from guitarvis_eval.real.run import (
    COMMITTED_DIR,
    RealSetError,
    load_items,
    needs_separator,
    score_items,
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
        description="GuitarSet and real-song evaluation. Measured, never gated.",
    )
    parser.add_argument(
        "--dataset",
        choices=("guitarset", "real"),
        default="guitarset",
        help="guitarset (default), or the real-song set from eval/real/",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="run transcription and structure on the audio too "
        "(needs `uv sync --extra eval-full` and `make eval-data ARGS=--audio`)",
    )
    parser.add_argument(
        "--split",
        choices=("test", "dev", "heldout"),
        default=None,
        help="guitarset: test is player 05 and is what gets committed; dev is "
        "players 00-04, for tuning MapperCosts (default: test). real: heldout "
        "is what gets committed; dev is for tuning (default: heldout)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="GuitarSet root (default: $GUITARSET_DIR, else the eval-data cache); "
        "for --dataset real, the real-set root (default: $GUITARVIS_REAL_DIR, "
        "else ~/.cache/guitarvis/real)",
    )
    parser.add_argument(
        "--committed-dir",
        type=Path,
        default=COMMITTED_DIR,
        help=argparse.SUPPRESS,  # where manifest.json lives; tests point it away
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=RESULTS_DIR,
        help="where the results file goes (default: eval/results/)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    valid = ("dev", "heldout") if args.dataset == "real" else ("test", "dev")
    if args.split is None:
        args.split = valid[-1] if args.dataset == "real" else "test"
    if args.split not in valid:
        parser.error(
            f"--split {args.split} is not a {args.dataset} split "
            f"(choose from {', '.join(valid)})"
        )
    if args.dataset == "real":
        return _main_real(args)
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


def _main_real(args: argparse.Namespace) -> int:
    mapper = ViterbiFretboardMapper()
    mode = "full" if args.full else "oracle"
    try:
        root = resolve_root(args.data_dir)
        items, skipped = load_items(
            args.split, root=root, committed=args.committed_dir, full=args.full
        )
    except (ManifestError, RealSetError, AnnotationError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if not items:
        if skipped:
            print(f"skipped (no audio): {', '.join(skipped)}", file=sys.stderr)
        print(f"error: no {args.split} excerpts to score", file=sys.stderr)
        return 1

    transcription: TranscriptionSettings | None = None
    with tempfile.TemporaryDirectory(prefix="guitarvis-eval-stems-") as stems:
        if args.full:
            try:
                import mir_eval  # noqa: F401  (fail now, not after minutes of audio)
                from guitarvis_worker.stages.separation import DemucsSeparator
                from guitarvis_worker.stages.structure import LibrosaStructureAnalyzer
                from guitarvis_worker.stages.transcription import (
                    BasicPitchTranscriber,
                )

                separator = (
                    DemucsSeparator(work_dir=Path(stems))
                    if needs_separator(items)
                    else None
                )
            except ImportError as error:
                print(
                    f"error: full mode needs the ML stack ({error}). "
                    "Run `uv sync --extra eval-full`.",
                    file=sys.stderr,
                )
                return 1
            transcriber = BasicPitchTranscriber()
            transcription = transcriber.settings
            scores = score_items(
                items,
                full=True,
                mapper=mapper,
                transcriber=transcriber,
                analyzer=LibrosaStructureAnalyzer(),
                separator=separator,
            )
        else:
            scores = score_items(items, full=False, mapper=mapper)

    rows = [item.row for item in items]
    by_id = {row.id: row for row in rows}
    tiers = {
        tier: summarize(members)
        for tier, members in group_by_tier(scores, rows).items()
    }
    summary = summarize(scores)
    written = write_results(
        mode=mode,
        split=args.split,
        costs=mapper.costs,
        summary=summary,
        excerpts=[redact(score_to_dict(s), by_id[s.name]) for s in scores],
        out_dir=args.out,
        transcription=transcription,
        dataset="real",
        extra={
            "tiers": tiers,
            "separation_gaps": separation_gaps(scores, rows),
            "skipped": skipped,
        },
    )
    _print_table(summary)
    for tier, totals in tiers.items():
        print(f"tier {tier}")
        _print_table({"all": totals["all"]})
    if skipped:
        print(f"skipped (no audio): {', '.join(skipped)}", file=sys.stderr)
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
