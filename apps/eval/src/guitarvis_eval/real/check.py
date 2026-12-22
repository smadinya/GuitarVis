"""Entry point for `make real-check`: run the alignment gate over the real set.

Deliberately outside `make check`: it needs the audio and the ml extra.

Every `open` and `own` row's result goes into its `truth.alignment` in the
committed manifest. A `local` row's result goes to `<real dir>/local/
alignment.json`, keyed by its opaque id, and nothing about it is written to
anything committed. Failures are printed by id; a `local` row's annotation
failure prints only its id and the error type. The offset is recorded, not
applied here: annotations are not rewritten, and the runner adds it in full
mode. A row that cannot be aligned at all loses any earlier result, so a stale
`passed: true` cannot outlive a broken row.

Exit status: 0 when every row aligned and passed, 1 when any failed or could
not be aligned, 2 when the set itself cannot be read.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from guitarvis_eval.real.align import ALIGNMENT_PASS, Alignment, align
from guitarvis_eval.real.annotation import AnnotationError, read_annotation
from guitarvis_eval.real.manifest import (
    ManifestError,
    annotation_path,
    audio_path,
    load_manifest,
    resolve_root,
)
from guitarvis_eval.real.run import COMMITTED_DIR, cell_label, window_length


def _record(result: Alignment) -> dict[str, Any]:
    return {
        "score": result.score,
        "offset_s": result.offset_s,
        "drift_s": result.drift_s,
        "passed": result.passed,
        "threshold": ALIGNMENT_PASS,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m guitarvis_eval.real.check",
        description="Align each real-set annotation to its audio (spec 016).",
    )
    parser.add_argument(
        "--real-dir",
        type=Path,
        default=None,
        help="audio and the local tier (default: $GUITARVIS_REAL_DIR, else "
        "~/.cache/guitarvis/real)",
    )
    parser.add_argument(
        "--committed-dir",
        type=Path,
        default=COMMITTED_DIR,
        help=argparse.SUPPRESS,  # where manifest.json lives; tests point it away
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    committed: Path = args.committed_dir
    manifest = committed / "manifest.json"
    try:
        root = resolve_root(args.real_dir)
        rows = load_manifest(manifest)
    except ManifestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    # None clears a row's earlier result.
    committed_results: dict[str, dict[str, Any] | None] = {}
    local_results: dict[str, dict[str, Any] | None] = {}
    failed: list[str] = []
    for row in rows:
        target = local_results if row.tier == "local" else committed_results
        target[row.id] = None
        audio = audio_path(row, root)
        if not audio.is_file():
            print(f"{row.id}: no audio under {root / 'audio'}", file=sys.stderr)
            failed.append(row.id)
            continue
        path = annotation_path(
            row, committed / "annotations", root / "local" / "annotations"
        )
        try:
            excerpt = read_annotation(
                path,
                excerpt_id=row.id,
                cell_label=cell_label(row),
                duration=window_length(row, root, path),
            )
            result = align(excerpt.notes, audio)
        except AnnotationError as error:
            if row.tier == "local":
                # Its message quotes onsets, pitches and frets.
                print(
                    f"{row.id}: annotation refused ({type(error).__name__})",
                    file=sys.stderr,
                )
            else:
                print(f"{row.id}: {error}", file=sys.stderr)
            failed.append(row.id)
            continue
        except ModuleNotFoundError as error:
            print(
                f"error: the alignment gate needs the ml extra "
                f"(`uv sync --extra ml`): {error}",
                file=sys.stderr,
            )
            return 2
        except Exception as error:
            # One bad file is one failed row. The type only: a decoder's
            # message could quote a local file.
            reason = type(error).__name__
            print(f"{row.id}: could not align ({reason})", file=sys.stderr)
            failed.append(row.id)
            continue
        target[row.id] = _record(result)
        verdict = "pass" if result.passed else "FAIL"
        print(
            f"{verdict} {row.id}: score {result.score:.2f} "
            f"(threshold {ALIGNMENT_PASS}), offset {result.offset_s:+.3f} s, "
            f"drift {result.drift_s:+.3f} s"
        )
        if not result.passed:
            failed.append(row.id)

    if committed_results:
        _write_committed(manifest, committed_results)
    if local_results:
        _write_local(root / "local" / "alignment.json", local_results)
    if failed:
        print(f"{len(failed)} failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def _replace(path: Path, text: str) -> None:
    """Write `text` to `path` through a temporary file, so a failed write
    leaves the old file whole."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _write_committed(manifest: Path, results: dict[str, dict[str, Any] | None]) -> None:
    raw_rows = json.loads(manifest.read_text())
    for raw in raw_rows:
        if raw["id"] not in results or raw.get("tier") == "local":
            continue
        result = results[raw["id"]]
        truth = raw.get("truth") or {}
        if result is None:
            truth.pop("alignment", None)
        else:
            truth["alignment"] = result
        if truth:
            raw["truth"] = truth
        else:
            raw.pop("truth", None)
    _replace(manifest, json.dumps(raw_rows, indent=2, ensure_ascii=False) + "\n")


def _write_local(path: Path, results: dict[str, dict[str, Any] | None]) -> None:
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            existing = json.loads(path.read_text())
        except ValueError:
            existing = {}
        if not isinstance(existing, dict):
            existing = {}
    for rid, result in results.items():
        if result is None:
            existing.pop(rid, None)
        else:
            existing[rid] = result
    path.parent.mkdir(parents=True, exist_ok=True)
    _replace(path, json.dumps(existing, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    sys.exit(main())
