"""Commercial songs and their tabs are never committed (spec 016, licence tiers)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git is not installed"
)


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("path", ["eval/real/local/x.json", "tmp/x"])
def test_gitignore_covers_the_local_directory(path):
    assert git("check-ignore", "-q", path).returncode == 0, f"{path} is not ignored"


def test_no_tracked_file_is_under_a_local_directory():
    listing = git("ls-files")
    assert listing.returncode == 0, listing.stderr
    offenders = [p for p in listing.stdout.splitlines() if "/local/" in p]
    assert offenders == []
