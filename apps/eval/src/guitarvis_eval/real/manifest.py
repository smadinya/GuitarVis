"""The real-song manifest: one row per excerpt, a licence tier, a split.

A `local` row is a commercial song. It carries an opaque id and nothing that
identifies the song, and an error about one names the row id and the offending
key, never a value, so local data cannot leak through a message.
"""

import json
import math
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Tier = Literal["open", "own", "local"]
RealSplit = Literal["dev", "heldout"]

_TIERS = ("open", "own", "local")
_SPLITS = ("dev", "heldout")
_CELL_KEYS = ("instrument", "tone", "source", "capture")
CELL_VALUES: dict[str, tuple[str, ...]] = {
    "instrument": ("acoustic", "electric"),
    "tone": ("clean", "distorted"),
    "source": ("solo", "full_mix"),
    "capture": ("studio", "phone"),
}
# Every id, song and pair is opaque, on every tier: a title cannot fit, and
# neither can a glob metacharacter in `audio_path`.
ID_PATTERN = r"^[A-Z]{1,2}\d{1,3}$"
_ID = re.compile(ID_PATTERN)
REPO_ROOT = Path(__file__).resolve().parents[5]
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
    member: str | None = None  # a path inside the archive at `url`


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


def checked_root(root: Path) -> Path:
    """`root` if its `local/` cannot reach git: outside the repository, or
    inside it where git ignores `<root>/local/`. Raises ManifestError
    otherwise, and when git is needed but missing. The path is not echoed."""
    resolved = root.expanduser().resolve()
    repo = REPO_ROOT.resolve()
    if not resolved.is_relative_to(repo):
        return root
    git = shutil.which("git")
    if git is not None:
        done = subprocess.run(
            [git, "-C", str(repo), "check-ignore", "-q", str(resolved / "local" / "x")],
            capture_output=True,
            check=False,
        )
        if done.returncode == 0:
            return root
    raise ManifestError(
        "the real dir is inside the repository and git has not ignored its "
        "local/ directory; use a directory outside the repository, or eval/real"
    )


def resolve_root(given: Path | None) -> Path:
    """The real dir to use: `given`, else `real_dir()`, checked."""
    return checked_root(given or real_dir())


def check_opaque(key: str, value: Any) -> None:
    """Raise ManifestError unless `value` is an opaque id. Never echoes it."""
    if not isinstance(value, str) or not _ID.match(value):
        raise ManifestError(f"{key} must match {ID_PATTERN}")


def check_cell(cell: Any) -> None:
    """Raise ManifestError unless `cell` is a grid cell. Never echoes values."""
    if not isinstance(cell, dict):
        raise ManifestError("cell is required")
    for key, allowed in CELL_VALUES.items():
        if cell.get(key) not in allowed:
            raise ManifestError(f"cell.{key} must be one of {', '.join(allowed)}")


def check_member(value: Any) -> None:
    """Raise ManifestError unless `value` is a safe path inside an archive:
    relative, no `..`, `.` or empty segment, no drive prefix, no NUL. It is
    only ever a lookup key in the archive, never a filesystem path."""
    if not isinstance(value, str) or not value:
        raise ManifestError("audio.member must be a path inside the archive")
    segments = re.split(r"[/\\]", value)
    if (
        "\0" in value
        or re.match(r"^[A-Za-z]:", value)
        or any(s in ("", ".", "..") for s in segments)
    ):
        raise ManifestError(
            "audio.member must be a relative path with no .. segment, "
            "no leading separator and no drive"
        )


def _seconds(value: Any) -> float:
    """A finite number of seconds; bools and NaN are not seconds."""
    if isinstance(value, bool):
        raise ValueError("a bool is not seconds")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("seconds must be finite")
    return number


def _parse_row(raw: Any, position: int) -> Row:
    if not isinstance(raw, dict):
        raise ManifestError(f"row {position}: not an object with an id")
    try:
        check_opaque("id", raw.get("id"))
    except ManifestError as error:
        raise ManifestError(f"row {position}: {error}") from None
    rid = raw["id"]

    def fail(reason: str) -> ManifestError:
        return ManifestError(f"{rid}: {reason}")

    for key in ("song", "pair"):
        if key in raw and not (key == "pair" and raw[key] is None):
            try:
                check_opaque(key, raw[key])
            except ManifestError as error:
                raise fail(str(error)) from None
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

    raw_cell: dict[str, str] = raw.get("cell")  # type: ignore[assignment]
    try:
        check_cell(raw_cell)
    except ManifestError as error:
        raise fail(str(error)) from None
    cell = Cell(**{key: raw_cell[key] for key in _CELL_KEYS})

    window: tuple[float, float] | None = None
    audio: AudioSource | None = None
    truth: dict[str, Any] | None = None
    if tier != "local":
        try:
            window = (_seconds(raw["window"]["start"]), _seconds(raw["window"]["end"]))
        except (KeyError, TypeError, ValueError) as error:
            raise fail("window needs finite start and end seconds") from error
        if window[1] <= window[0]:
            raise fail("window must end after it starts")
        raw_audio = raw.get("audio")
        if tier == "open" or raw_audio is not None:
            if not isinstance(raw_audio, dict):
                raise fail("an open row needs audio")
            for key in _AUDIO_KEYS:
                if not isinstance(raw_audio.get(key), str) or not raw_audio[key]:
                    raise fail(f"audio.{key} is required")
            member = raw_audio.get("member")
            if "member" in raw_audio:
                try:
                    check_member(member)
                except ManifestError as error:
                    raise fail(str(error)) from None
            audio = AudioSource(
                **{key: raw_audio[key] for key in _AUDIO_KEYS}, member=member
            )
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
    """The existing `<root>/audio/<id>.*` file, else `<id>.wav`. A name with
    `.part` in it is an unfinished cut and never the excerpt."""
    folder = root / "audio"
    found = (
        sorted(p for p in folder.glob(f"{row.id}.*") if ".part" not in p.name)
        if folder.is_dir()
        else []
    )
    return found[0] if found else folder / f"{row.id}.wav"
