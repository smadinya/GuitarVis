"""Shared helpers for the real-add / real-data tests."""

import json
import math
import shutil
import struct
import wave
from pathlib import Path

import pytest

STANDARD = ["E2", "A2", "D3", "G3", "B3", "E4"]
RATE = 8000

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg is not installed"
)


def cell():
    return {"instrument": "acoustic", "tone": "clean", "source": "solo",
            "capture": "studio"}  # fmt: skip


CELL = "instrument=acoustic,tone=clean,source=solo,capture=studio"


def write_wav(path: Path, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(
            b"".join(
                struct.pack("<h", int(3000 * math.sin(i / 10)))
                for i in range(int(RATE * seconds))
            )
        )


def duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def annotation(fret: int = 0, midi: int = 40) -> dict:
    return {
        "tuning": STANDARD,
        "notes": [
            {"onset": 0.5, "duration": 0.5, "midi": midi, "string": 0, "fret": fret}
        ],
    }


def make_committed(tmp_path: Path, rows: list | None = None) -> Path:
    committed = tmp_path / "committed"
    (committed / "annotations").mkdir(parents=True)
    (committed / "manifest.json").write_text(json.dumps(rows or [], indent=2))
    return committed


def write_zip(path: Path, members: dict[str, bytes]) -> None:
    """A zip whose member names are used as given, hostile ones included."""
    import zipfile

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
