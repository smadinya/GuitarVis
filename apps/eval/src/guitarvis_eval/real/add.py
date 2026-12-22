"""`make real-add`: add one own or local take to the real set.

Everything is validated before anything is written, and a failure leaves no
partial files. A `local` take writes its annotation and index entry only under
`<real dir>/local/`; the committed manifest gets an opaque row and nothing
else. Nothing about a local take (title, source path, window) is printed or
put in an error message: only its id.
"""

import argparse
import json
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from guitarvis_eval.real.annotation import AnnotationError, read_annotation
from guitarvis_eval.real.data import cut_window
from guitarvis_eval.real.manifest import ManifestError, load_manifest, real_dir
from guitarvis_eval.real.run import COMMITTED_DIR, cell_label
from guitarvis_eval.real.tabimport import (
    TabImportError,
    import_guitarpro,
    import_musicxml,
    to_annotation_json,
)

_CELL_KEYS = ("instrument", "tone", "source", "capture")
_GP_SUFFIXES = {".gp3", ".gp4", ".gp5", ".gpx", ".gp"}


class AddError(Exception):
    """A take that cannot be added."""


def _parse_cell(text: str) -> dict[str, str]:
    try:
        pairs = dict(item.split("=", 1) for item in text.split(","))
    except ValueError as error:
        raise AddError(
            "--cell must be instrument=…,tone=…,source=…,capture=…"
        ) from error
    if sorted(pairs) != sorted(_CELL_KEYS):
        raise AddError(f"--cell needs exactly the keys {', '.join(_CELL_KEYS)}")
    return {key: pairs[key] for key in _CELL_KEYS}


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m guitarvis_eval.real.add",
        description="Add an own or local take to the real set (spec 016).",
    )
    p.add_argument("--id", required=True)
    p.add_argument("--song", required=True)
    p.add_argument("--audio", type=Path, required=True, help="the source recording")
    truth = p.add_mutually_exclusive_group(required=True)
    truth.add_argument("--tab", type=Path)
    truth.add_argument("--annotation", type=Path)
    p.add_argument("--bars", type=int, nargs=2, metavar=("FIRST", "LAST"),
                   help="bars to import from --tab (1-based, inclusive)")  # fmt: skip
    p.add_argument("--track", type=int, default=0, help="Guitar Pro track index")
    p.add_argument("--tab-start", type=float, default=0.0,
                   help="seconds into the bars where the window begins")  # fmt: skip
    p.add_argument("--allow-repeats", action="store_true")
    p.add_argument("--cell", required=True)
    p.add_argument("--window", type=float, nargs=2, required=True,
                   metavar=("START", "END"))  # fmt: skip
    p.add_argument("--tier", choices=("own", "local"), required=True)
    p.add_argument("--split", choices=("dev", "heldout"), required=True)
    p.add_argument("--pair", default=None, help="id of the solo excerpt it pairs with")
    p.add_argument("--title", default=None, help="local only: kept in local/index.json")
    p.add_argument("--real-dir", type=Path, default=None)
    p.add_argument("--committed-dir", type=Path, default=COMMITTED_DIR,
                   help=argparse.SUPPRESS)  # fmt: skip
    return p


def _annotation_json(args: argparse.Namespace) -> dict[str, Any]:
    if args.annotation is not None:
        try:
            data = json.loads(args.annotation.read_text())
        except (OSError, ValueError) as error:
            raise AddError("cannot read the annotation") from error
        if not isinstance(data, dict):
            raise AddError("the annotation must be an object")
        return data
    if args.bars is None:
        raise AddError("--tab needs --bars FIRST LAST")
    first, last = args.bars
    try:
        if args.tab.suffix.lower() in _GP_SUFFIXES:
            tab = import_guitarpro(
                args.tab, track=args.track, start_bar=first, end_bar=last,
                allow_repeats=args.allow_repeats,
            )  # fmt: skip
        else:
            tab = import_musicxml(
                args.tab, start_bar=first, end_bar=last,
                allow_repeats=args.allow_repeats,
            )  # fmt: skip
    except TabImportError as error:
        raise AddError(str(error)) from error
    return to_annotation_json(tab, window_start=args.tab_start)


def _add(args: argparse.Namespace) -> None:
    root: Path = args.real_dir or real_dir()
    committed: Path = args.committed_dir
    manifest = committed / "manifest.json"
    start, end = args.window
    if end <= start:
        raise AddError("the window must end after it starts")
    local = args.tier == "local"

    row: dict[str, Any] = {"id": args.id, "song": args.song}
    if args.pair is not None:
        row["pair"] = args.pair
    row.update(tier=args.tier, split=args.split, cell=_parse_cell(args.cell))
    if not local:
        row["window"] = {"start": start, "end": end}

    try:
        existing: list[dict[str, Any]] = json.loads(manifest.read_text())
        load_manifest(manifest)
    except (OSError, ValueError) as error:
        raise AddError("cannot read the manifest") from error
    except ManifestError as error:
        raise AddError(f"the manifest is broken: {error}") from error
    if any(r.get("id") == args.id for r in existing):
        raise AddError(f"{args.id}: id already exists")

    with tempfile.TemporaryDirectory() as stage_name:
        stage = Path(stage_name)
        # Row rules, including song/split consistency, via the manifest loader.
        candidate = stage / "manifest.json"
        candidate.write_text(json.dumps([*existing, row]))
        try:
            load_manifest(candidate)
        except ManifestError as error:
            raise AddError(str(error)) from error

        annotation = stage / f"{args.id}.json"
        annotation.write_text(json.dumps(_annotation_json(args), indent=2) + "\n")
        try:
            read_annotation(
                annotation, excerpt_id=args.id,
                cell_label=cell_label(_row_of(candidate, args.id)),
                duration=end - start,
            )  # fmt: skip
        except AnnotationError as error:
            raise AddError(str(error)) from error

        wav = stage / f"{args.id}.wav"
        cut_window(args.audio, start, end, wav)

        # Everything is valid; now write.
        ann_dir = (
            (root / "local" / "annotations") if local else committed / "annotations"
        )
        ann_dir.mkdir(parents=True, exist_ok=True)
        (root / "audio").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wav, root / "audio" / wav.name)
        shutil.copyfile(annotation, ann_dir / annotation.name)
        if local:
            _write_index(root / "local" / "index.json", args.id, start, end, args.title)
        tmp = manifest.with_name(manifest.name + ".tmp")
        tmp.write_text(
            json.dumps([*existing, row], indent=2, ensure_ascii=False) + "\n"
        )
        tmp.replace(manifest)


def _row_of(path: Path, rid: str) -> Any:
    return next(r for r in load_manifest(path) if r.id == rid)


def _write_index(
    path: Path, rid: str, start: float, end: float, title: str | None
) -> None:
    index: dict[str, Any] = {}
    if path.is_file():
        index = json.loads(path.read_text())
    entry: dict[str, Any] = {"window": [start, end]}
    if title:
        entry["title"] = title
    index[rid] = entry
    path.write_text(json.dumps(index, indent=2) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        _add(args)
    except (AddError, OSError) as error:
        if args.tier == "local":
            # A message could quote a title, a path or a window.
            print(f"error: {args.id}: not added ({type(error).__name__})",
                  file=sys.stderr)  # fmt: skip
        else:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"added {args.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
