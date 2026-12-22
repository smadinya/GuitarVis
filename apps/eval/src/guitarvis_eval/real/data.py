"""`make real-data`: fetch the `open` rows' audio and cut each excerpt window.

The manifest's MD5 is of the downloaded source file. A row with
`audio.member` downloads an archive instead, cached once per MD5 as
`source/<md5>.zip` and shared by every row that names it; the member is
streamed out of it into a temp file, never extracted by name. The source is cached
under `<real dir>/source/`, then the manifest window is cut out of it into
`<real dir>/audio/<id>.wav`, because the runner treats that file as already
being the excerpt (annotation onsets are window-relative).

`own` and `local` rows have no URL. Rows whose audio is absent are listed by
opaque id only.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import wave
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from guitarvis_eval.download import CHUNK, ChecksumMismatch, md5_of
from guitarvis_eval.real.manifest import (
    ManifestError,
    Row,
    check_member,
    load_manifest,
    resolve_root,
)
from guitarvis_eval.real.run import COMMITTED_DIR

# One place for both `real-data` and `real-add`. Read at call time.
MAX_ARCHIVE_BYTES = 1 << 30
MAX_MEMBER_BYTES = 1 << 29
MAX_SOURCE_BYTES = 1 << 30  # a plain source file, same bound as an archive

_MD5 = re.compile(r"[0-9a-f]{32}")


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


def _copy_capped(src: Any, out: Any, cap: int, what: str) -> None:
    """Copy `src` to `out`, raising OSError once more than `cap` bytes arrive."""
    total = 0
    while chunk := src.read(CHUNK):
        total += len(chunk)
        if total > cap:
            raise OSError(f"the {what} is larger than the {cap}-byte cap")
        out.write(chunk)


def _download(url: str, md5: str, source: Path, label: str) -> Path:
    """`source` holds `url`'s bytes, whose MD5 is `md5`. A cached file with the
    right MD5 is reused; a wrong download is removed, never kept."""
    if source.is_file() and md5_of(source) == md5:
        return source
    source.parent.mkdir(parents=True, exist_ok=True)
    partial = source.with_name(source.name + ".part")
    cap = MAX_ARCHIVE_BYTES if source.suffix == ".zip" else MAX_SOURCE_BYTES
    try:
        with (
            urllib.request.urlopen(url, timeout=60) as response,
            partial.open("wb") as out,
        ):
            declared = response.headers.get("Content-Length")
            if declared is not None and declared.isdigit() and int(declared) > cap:
                raise OSError(f"the download is larger than the {cap}-byte cap")
            _copy_capped(response, out, cap, "download")
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    actual = md5_of(partial)
    if actual != md5:
        partial.unlink()
        raise ChecksumMismatch(f"{label}: expected MD5 {md5}, got {actual}")
    partial.replace(source)
    return source


def _fetch_source(row: Row, root: Path) -> Path:
    assert row.audio is not None
    suffix = Path(urlparse(row.audio.url).path).suffix or ".audio"
    source = root / "source" / f"{row.id}{suffix}"
    return _download(row.audio.url, row.audio.md5, source, row.id)


def _fetch_archive(row: Row, root: Path) -> Path:
    """The archive at the row's URL, cached once per MD5 as `source/<md5>.zip`."""
    assert row.audio is not None
    md5 = row.audio.md5.lower()
    if not _MD5.fullmatch(md5):
        raise OSError(f"{row.id}: the archive's MD5 is not 32 hex digits")
    return _download(row.audio.url, md5, root / "source" / f"{md5}.zip", row.id)


def extract_member(archive: Path, member: str, dest: Path) -> None:
    """Stream the archive entry named `member` into the file `dest`.

    `member` is only a lookup key: it is checked, never turned into a path, and
    nothing is extracted but that one entry, into `dest`, which the caller
    chose. Raises OSError if the name is unsafe or not in the archive.
    """
    try:
        check_member(member)
    except ManifestError as error:
        raise OSError(f"the archive member is refused: {error}") from None
    try:
        with zipfile.ZipFile(archive) as z:
            try:
                info = z.getinfo(member)
            except KeyError:
                raise OSError("the member is not in the archive") from None
            if info.is_dir():
                raise OSError("the member is a directory, not audio")
            cap = MAX_MEMBER_BYTES
            if info.file_size > cap:
                raise OSError(f"the member is larger than the {cap}-byte cap")
            dest.parent.mkdir(parents=True, exist_ok=True)
            # The header's size may lie: count what actually comes out.
            with z.open(info) as src, dest.open("wb") as out:
                _copy_capped(src, out, cap, "member")
    except zipfile.BadZipFile as error:
        raise OSError("the archive is not a readable zip") from error
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def _cut_row(row: Row, root: Path, target: Path) -> None:
    assert row.audio is not None and row.window is not None
    if row.audio.member is None:
        cut_window(_fetch_source(row, root), row.window[0], row.window[1], target)
        return
    archive = _fetch_archive(row, root)
    # A temp file of ours in source/, named by mkstemp: nothing from the
    # archive decides where it lands. It ends in .part, so it is never audio.
    (root / "source").mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=root / "source", prefix=".member-", suffix=".part")
    os.close(fd)
    temp = Path(name)
    try:
        extract_member(archive, row.audio.member, temp)
        cut_window(temp, row.window[0], row.window[1], target)
    finally:
        temp.unlink(missing_ok=True)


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
            _cut_row(row, root, target)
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
