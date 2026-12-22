"""`make real-data`: fetch the `open` rows' audio and cut each excerpt window.

The manifest's MD5 is of the downloaded source file. The source is cached
under `<real dir>/source/`, then the manifest window is cut out of it into
`<real dir>/audio/<id>.wav`, because the runner treats that file as already
being the excerpt (annotation onsets are window-relative).

`own` and `local` rows have no URL. Rows whose audio is absent are listed by
opaque id only.
"""

import argparse
import shutil
import subprocess
import sys
import urllib.request
import wave
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlparse

from guitarvis_eval.download import CHUNK, ChecksumMismatch, md5_of
from guitarvis_eval.real.manifest import (
    ManifestError,
    Row,
    load_manifest,
    resolve_root,
)
from guitarvis_eval.real.run import COMMITTED_DIR


def cut_window(source: Path, start: float, end: float, out: Path) -> None:
    """Cut [start, end) of `source` into the mono wav `out` with ffmpeg.

    Raises OSError if ffmpeg is missing or fails. Its output is not echoed: a
    local file's name could be in it. The cut is made in `.<name>.part`, which
    `audio_path` never returns, and removed if anything goes wrong.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(f".{out.name}.part")
    argv = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", str(start), "-to", str(end),
        "-i", str(source), "-ac", "1", "-f", "wav", str(partial),
    ]  # fmt: skip
    try:
        try:
            done = subprocess.run(argv, capture_output=True, check=False)
        except FileNotFoundError as error:
            raise OSError("ffmpeg is not installed") from error
        if done.returncode != 0 or not partial.is_file():
            raise OSError(f"ffmpeg could not cut the window (exit {done.returncode})")
        try:
            with wave.open(str(partial), "rb") as produced:
                got = produced.getnframes() / produced.getframerate()
        except (wave.Error, EOFError, ZeroDivisionError):
            got = 0.0
        if got < (end - start) - 0.1:
            raise OSError("the source is shorter than the window")
        partial.replace(out)
    finally:
        partial.unlink(missing_ok=True)


def _fetch_source(row: Row, root: Path) -> Path:
    assert row.audio is not None
    suffix = Path(urlparse(row.audio.url).path).suffix or ".audio"
    source = root / "source" / f"{row.id}{suffix}"
    if source.is_file() and md5_of(source) == row.audio.md5:
        return source
    source.parent.mkdir(parents=True, exist_ok=True)
    partial = source.with_name(source.name + ".part")
    with (
        urllib.request.urlopen(row.audio.url, timeout=60) as response,
        partial.open("wb") as out,
    ):
        shutil.copyfileobj(response, out, CHUNK)
    actual = md5_of(partial)
    if actual != row.audio.md5:
        partial.unlink()
        raise ChecksumMismatch(f"{row.id}: expected MD5 {row.audio.md5}, got {actual}")
    partial.replace(source)
    return source


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m guitarvis_eval.real.data",
        description="Fetch the real set's open audio (spec 016).",
    )
    parser.add_argument("--real-dir", type=Path, default=None)
    parser.add_argument(
        "--committed-dir", type=Path, default=COMMITTED_DIR, help=argparse.SUPPRESS
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        root = resolve_root(args.real_dir)
        rows = load_manifest(args.committed_dir / "manifest.json")
    except ManifestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    missing: list[str] = []
    for row in rows:
        target = root / "audio" / f"{row.id}.wav"
        if target.is_file():
            continue
        if row.tier != "open":
            missing.append(row.id)
            continue
        assert row.audio is not None and row.window is not None
        print(f"{row.id}: fetching", file=sys.stderr)
        try:
            source = _fetch_source(row, root)
            cut_window(source, row.window[0], row.window[1], target)
        except (OSError, ChecksumMismatch) as error:
            print(f"error: {row.id}: {error}", file=sys.stderr)
            return 1
    if missing:
        print("audio missing (own and local rows; add it with `make real-add`):")
        for rid in missing:
            print(rid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
