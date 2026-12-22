"""The real-song manifest: one row per excerpt, a licence tier, a split.

A `local` row is a commercial song. It carries an opaque id and nothing that
identifies the song, and an error about one names the row id and the offending
key, never a value, so local data cannot leak through a message.
"""

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Tier = Literal["open", "own", "local"]
RealSplit = Literal["dev", "heldout"]

_TIERS = ("open", "own", "local")
_SPLITS = ("dev", "heldout")
_CELL_KEYS = ("instrument", "tone", "source", "capture")
_LOCAL_KEYS = frozenset({"id", "song", "pair", "tier", "split", "cell"})
_OPEN_KEYS = _LOCAL_KEYS | {"window", "audio", "truth"}
_AUDIO_KEYS = ("url", "md5", "license", "attribution")
_SOLO = "solo"


class ManifestError(Exception):
    """A manifest that breaks the tier, split or pairing rules."""


@dataclass(frozen=True)
class Cell:
    instrument: str
    tone: str
    source: str
    capture: str


@dataclass(frozen=True)
class AudioSource:
    url: str
    md5: str
    license: str
    attribution: str


@dataclass(frozen=True)
class Row:
    id: str
    song: str
    tier: Tier
    split: RealSplit
    cell: Cell
    pair: str | None
    window: tuple[float, float] | None  # None for local
    audio: AudioSource | None
    truth: dict[str, Any] | None  # raw manifest object; None for local


def real_dir() -> Path:
    """Where audio and the local tier live: $GUITARVIS_REAL_DIR or the cache."""
    env = os.environ.get("GUITARVIS_REAL_DIR")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "guitarvis" / "real"


def _parse_row(raw: Any, position: int) -> Row:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
        raise ManifestError(f"row {position}: not an object with an id")
    rid = raw["id"]

    def fail(reason: str) -> ManifestError:
        return ManifestError(f"{rid}: {reason}")

    tier = raw.get("tier")
    if tier not in _TIERS:
        raise fail("tier must be open, own or local")
    allowed = _LOCAL_KEYS if tier == "local" else _OPEN_KEYS
    for key in raw:
        if key not in allowed:
            raise fail(f"key {key!r} is not allowed on a {tier} row")
    split = raw.get("split")
    if split not in _SPLITS:
        raise fail("split must be dev or heldout")
    song = raw.get("song")
    if not isinstance(song, str) or not song:
        raise fail("song is required")
    pair = raw.get("pair")
    if pair is not None and not isinstance(pair, str):
        raise fail("pair must be an id")

    raw_cell = raw.get("cell")
    if not isinstance(raw_cell, dict):
        raise fail("cell is required")
    for key in _CELL_KEYS:
        if not isinstance(raw_cell.get(key), str):
            raise fail(f"cell.{key} is required")
    cell = Cell(**{key: raw_cell[key] for key in _CELL_KEYS})

    window: tuple[float, float] | None = None
    audio: AudioSource | None = None
    truth: dict[str, Any] | None = None
    if tier != "local":
        try:
            window = (float(raw["window"]["start"]), float(raw["window"]["end"]))
        except (KeyError, TypeError, ValueError) as error:
            raise fail("window needs start and end") from error
        if window[1] <= window[0]:
            raise fail("window must end after it starts")
        raw_audio = raw.get("audio")
        if tier == "open" or raw_audio is not None:
            if not isinstance(raw_audio, dict):
                raise fail("an open row needs audio")
            for key in _AUDIO_KEYS:
                if not isinstance(raw_audio.get(key), str) or not raw_audio[key]:
                    raise fail(f"audio.{key} is required")
            audio = AudioSource(**{key: raw_audio[key] for key in _AUDIO_KEYS})
        truth = raw.get("truth")
        if truth is not None and not isinstance(truth, dict):
            raise fail("truth must be an object")

    return Row(
        id=rid, song=song, tier=tier, split=split, cell=cell, pair=pair,
        window=window, audio=audio, truth=truth,
    )  # fmt: skip


def load_manifest(path: Path) -> list[Row]:
    """Read and check the manifest. Raises ManifestError on any broken rule."""
    try:
        raw_rows = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ManifestError(f"cannot read manifest: {error!r}") from error
    if not isinstance(raw_rows, list):
        raise ManifestError("manifest must be a list of rows")
    rows = [_parse_row(raw, i) for i, raw in enumerate(raw_rows)]

    by_id: dict[str, Row] = {}
    for row in rows:
        if row.id in by_id:
            raise ManifestError(f"{row.id}: id is used twice")
        by_id[row.id] = row
    song_split: dict[str, str] = {}
    for row in rows:
        if song_split.setdefault(row.song, row.split) != row.split:
            raise ManifestError(
                f"{row.id}: song {row.song} straddles the dev/heldout split"
            )
    for row in rows:
        if row.pair is None:
            continue
        partner = by_id.get(row.pair)
        if partner is None:
            raise ManifestError(f"{row.id}: pair {row.pair} does not exist")
        if partner.cell.source != _SOLO:
            raise ManifestError(f"{row.id}: pair {row.pair} is not a solo excerpt")
    return rows


def rows_for(rows: Sequence[Row], split: RealSplit) -> list[Row]:
    return [r for r in rows if r.split == split]


def tuning_rows(rows: Sequence[Row]) -> list[Row]:
    """Dev rows only: the one call a sweep or tuning command may use."""
    return rows_for(rows, "dev")


def annotation_path(row: Row, committed: Path, local: Path) -> Path:
    """Local truth lives under `local`; everything else is committed."""
    return (local if row.tier == "local" else committed) / f"{row.id}.json"


def audio_path(row: Row, root: Path) -> Path:
    """The existing `<root>/audio/<id>.*` file, else `<id>.wav`."""
    folder = root / "audio"
    found = sorted(folder.glob(f"{row.id}.*")) if folder.is_dir() else []
    return found[0] if found else folder / f"{row.id}.wav"
