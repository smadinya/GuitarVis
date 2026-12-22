"""`make real-add`: add one own or local take to the real set.

Everything is validated before anything is written, and a failure leaves no
partial files. A `local` take writes its annotation and index entry only under
`<real dir>/local/`; the committed manifest gets an opaque row and nothing
else. Nothing about a local take (title, source path, window) is printed or
put in an error message: only its id.
"""

import argparse
import json
import math
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from guitarvis_eval.real.annotation import AnnotationError, read_annotation
from guitarvis_eval.real.data import cut_window
from guitarvis_eval.real.manifest import (
    ManifestError,
    check_cell,
    check_opaque,
    load_manifest,
    resolve_root,
)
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
    cell = {key: pairs[key] for key in _CELL_KEYS}
    try:
        check_cell(cell)
    except ManifestError as error:
        raise AddError(f"--{error}") from None
    return cell


def _check_identifiers(args: argparse.Namespace) -> None:
    """--id, --song and --pair are opaque on every tier. Never echoed."""
    for key in ("id", "song", "pair"):
        value = getattr(args, key)
        if key == "pair" and value is None:
            continue
        try:
            check_opaque(f"--{key}", value)
        except ManifestError as error:
            raise AddError(str(error)) from None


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
    p.add_argument("--tab-start", type=float, default=None,
                   help="required with --tab: seconds on the TAB's own clock, "
                   "from the first imported bar, where the excerpt begins. "
                   "Unlike --window: seconds in the source recording.")  # fmt: skip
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
    if args.tab_start is None:
        raise AddError("--tab needs --tab-start (tab seconds; not --window)")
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
    # Every check that needs no file comes before anything is read or written.
    _check_identifiers(args)
    cell = _parse_cell(args.cell)
    if not all(math.isfinite(v) for v in args.window):
        raise AddError("the window must be finite seconds")
    try:
        root = resolve_root(args.real_dir)
    except ManifestError as error:
        raise AddError(str(error)) from None
    committed: Path = args.committed_dir
    manifest = committed / "manifest.json"
    start, end = args.window
    if end <= start:
        raise AddError("the window must end after it starts")
    local = args.tier == "local"

    row: dict[str, Any] = {"id": args.id, "song": args.song}
    if args.pair is not None:
        row["pair"] = args.pair
    row.update(tier=args.tier, split=args.split, cell=cell)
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

        index_path = root / "local" / "index.json"
        index_before: str | None = None
        new_index = ""
        if local:
            if index_path.is_file():
                index_before = index_path.read_text()
            new_index = _index_text(index_before, args.id, start, end, args.title)

        # Everything is valid; now write, undoing it all if a write fails.
        ann_dir = (
            (root / "local" / "annotations") if local else committed / "annotations"
        )
        made: list[Path] = []
        tmp = manifest.with_name(manifest.name + ".tmp")
        try:
            ann_dir.mkdir(parents=True, exist_ok=True)
            (root / "audio").mkdir(parents=True, exist_ok=True)
            for src, dest in (
                (wav, root / "audio" / wav.name),
                (annotation, ann_dir / annotation.name),
            ):
                made.append(dest)
                shutil.copyfile(src, dest)
            if local:
                index_path.write_text(new_index)
            tmp.write_text(
                json.dumps([*existing, row], indent=2, ensure_ascii=False) + "\n"
            )
            tmp.replace(manifest)
        except BaseException:
            for path in [*made, tmp]:
                path.unlink(missing_ok=True)
            if local:
                if index_before is None:
                    index_path.unlink(missing_ok=True)
                else:
                    index_path.write_text(index_before)
            raise


def _row_of(path: Path, rid: str) -> Any:
    return next(r for r in load_manifest(path) if r.id == rid)


def _index_text(
    before: str | None, rid: str, start: float, end: float, title: str | None
) -> str:
    index: dict[str, Any] = json.loads(before) if before is not None else {}
    entry: dict[str, Any] = {"window": [start, end]}
    if title:
        entry["title"] = title
    index[rid] = entry
    return json.dumps(index, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        _add(args)
    except Exception as error:
        if args.tier == "local":
            # A message could quote a title, a path or a window, and an id
            # that is not opaque could itself be a title.
            try:
                check_opaque("--id", args.id)
                rid = args.id
            except ManifestError:
                rid = "(refused id)"
            print(f"error: {rid}: not added ({type(error).__name__})",
                  file=sys.stderr)  # fmt: skip
        else:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"added {args.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
