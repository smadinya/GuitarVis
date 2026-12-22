"""Loading and scoring the real set for the runner.

Which rows, their truth, their audio, and what to skip. Nothing here imports
the ML stack: stages arrive by injection.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from guitarvis_core.contracts import (
    FretboardMapper,
    Separator,
    StructureAnalyzer,
    Transcriber,
)

from guitarvis_eval.baseline import LowestFretMapper
from guitarvis_eval.dataset import Excerpt
from guitarvis_eval.real.annotation import read_annotation
from guitarvis_eval.real.manifest import (
    Row,
    annotation_path,
    audio_path,
    load_manifest,
    rows_for,
)
from guitarvis_eval.results import REPO_ROOT
from guitarvis_eval.runner import ExcerptScore, score_full, score_oracle

COMMITTED_DIR = REPO_ROOT / "eval" / "real"


class RealSetError(Exception):
    """The real set cannot be scored as asked."""


@dataclass(frozen=True)
class Item:
    row: Row
    excerpt: Excerpt
    audio: Path


def cell_label(row: Row) -> str:
    c = row.cell
    return f"{c.instrument}/{c.tone}/{c.source}/{c.capture}"


def _local_window(root: Path, row: Row) -> float | None:
    """Read only the window length from the owner's index. Nothing else in it
    is looked at."""
    try:
        index = json.loads((root / "local" / "index.json").read_text())
        start, end = index[row.id]["window"]
        return float(end) - float(start)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def _last_note_end(path: Path) -> float:
    try:
        notes = json.loads(path.read_text())["notes"]
        return max(float(n["onset"]) + float(n["duration"]) for n in notes)
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0  # read_annotation then refuses the file with its own message


def window_length(row: Row, root: Path, annotation: Path) -> float:
    """The excerpt's length: its window, the owner's index for a `local` row,
    else the end of the annotation's last note."""
    if row.window is not None:
        return row.window[1] - row.window[0]
    return _local_window(root, row) or _last_note_end(annotation)


def load_items(
    split: str,
    *,
    root: Path,
    committed: Path = COMMITTED_DIR,
    full: bool,
) -> tuple[list[Item], list[str]]:
    """(items to score, ids skipped). In full mode a missing `local` audio file
    skips its row; a missing `open` or `own` one is an error, raised before
    any transcription."""
    rows = rows_for(load_manifest(committed / "manifest.json"), split)  # type: ignore[arg-type]
    items: list[Item] = []
    skipped: list[str] = []
    missing: list[str] = []
    for row in rows:
        audio = audio_path(row, root)
        if full and not audio.is_file():
            (skipped if row.tier == "local" else missing).append(row.id)
            continue
        path = annotation_path(
            row, committed / "annotations", root / "local" / "annotations"
        )
        duration = window_length(row, root, path)
        excerpt = read_annotation(
            path, excerpt_id=row.id, cell_label=cell_label(row), duration=duration
        )
        items.append(Item(row, excerpt, audio))
    if missing:
        raise RealSetError(
            f"{len(missing)} audio file(s) missing: {', '.join(missing)}. "
            f"Expected under {root / 'audio'}."
        )
    return items, skipped


def needs_separator(items: list[Item]) -> bool:
    return any(item.row.cell.source == "full_mix" for item in items)


def score_items(
    items: list[Item],
    *,
    full: bool,
    mapper: FretboardMapper,
    transcriber: Transcriber | None = None,
    analyzer: StructureAnalyzer | None = None,
    separator: Separator | None = None,
) -> list[ExcerptScore]:
    scores: list[ExcerptScore] = []
    baseline = LowestFretMapper()
    for item in items:
        if not full:
            scores.append(score_oracle(item.excerpt, mapper, baseline))
            continue
        assert transcriber is not None
        scores.append(
            score_full(
                item.excerpt,
                item.audio,
                transcriber=transcriber,
                analyzer=analyzer,
                mapper=mapper,
                separator=separator if item.row.cell.source == "full_mix" else None,
            )
        )
    return scores
