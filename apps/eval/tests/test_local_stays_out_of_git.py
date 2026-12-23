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


def test_every_real_command_refuses_an_unignored_real_dir_in_the_repo(tmp_path):
    """A real dir inside the repository is only allowed where git ignores its
    local/ directory, so the local tier cannot become untracked-but-addable."""
    from guitarvis_eval.real.manifest import ManifestError, checked_root

    with pytest.raises(ManifestError):
        checked_root(ROOT / "not-ignored-real-dir")
    assert checked_root(ROOT / "eval" / "real") == ROOT / "eval" / "real"
    assert checked_root(tmp_path) == tmp_path


@pytest.mark.parametrize("module", ["check", "data"])
def test_check_and_data_refuse_an_unignored_real_dir(module, tmp_path, capsys):
    import importlib

    main = importlib.import_module(f"guitarvis_eval.real.{module}").main
    committed = tmp_path / "committed"
    committed.mkdir()
    (committed / "manifest.json").write_text("[]")
    inside = ROOT / "not-ignored-real-dir"
    code = main(["--real-dir", str(inside), "--committed-dir", str(committed)])
    assert code == 2
    assert "ignored" in capsys.readouterr().err
    assert not inside.exists()


def test_the_runner_refuses_an_unignored_real_dir(tmp_path, capsys):
    from guitarvis_eval.__main__ import main

    committed = tmp_path / "committed"
    committed.mkdir()
    (committed / "manifest.json").write_text("[]")
    inside = ROOT / "not-ignored-real-dir"
    code = main(
        ["--dataset", "real", "--data-dir", str(inside),
         "--committed-dir", str(committed), "--out", str(tmp_path)]
    )  # fmt: skip
    assert code == 1
    assert "ignored" in capsys.readouterr().err
    assert not inside.exists()
