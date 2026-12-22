"""Entry point for `make real-check`: run the alignment gate over the real set.

Deliberately outside `make check`: it needs the audio and the ml extra.

Every `open` and `own` row's result goes into its `truth.alignment` in the
committed manifest. A `local` row's result goes to `<real dir>/local/
alignment.json`, keyed by its opaque id, and nothing about it is written to
anything committed. Failures are printed by id. The offset is recorded, not
applied: annotations are not rewritten here.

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
    real_dir,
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
    root: Path = args.real_dir or real_dir()
    committed: Path = args.committed_dir
    manifest = committed / "manifest.json"
    try:
        rows = load_manifest(manifest)
    except ManifestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    committed_results: dict[str, dict[str, Any]] = {}
    local_results: dict[str, dict[str, Any]] = {}
    failed: list[str] = []
    for row in rows:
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
        target = local_results if row.tier == "local" else committed_results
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


def _write_committed(manifest: Path, results: dict[str, dict[str, Any]]) -> None:
    raw_rows = json.loads(manifest.read_text())
    for raw in raw_rows:
        result = results.get(raw["id"])
        if result is None or raw.get("tier") == "local":
            continue
        truth = raw.get("truth") or {}
        truth["alignment"] = result
        raw["truth"] = truth
    manifest.write_text(json.dumps(raw_rows, indent=2, ensure_ascii=False) + "\n")


def _write_local(path: Path, results: dict[str, dict[str, Any]]) -> None:
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            existing = json.loads(path.read_text())
        except ValueError:
            existing = {}
    existing.update(results)
    path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    sys.exit(main())
