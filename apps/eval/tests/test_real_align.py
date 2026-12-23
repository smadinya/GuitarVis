"""The alignment gate (spec 016): independent of the transcriber under test.

The audio here is synthetic, written with the standard-library `wave` module:
a click at each note's onset and a decaying harmonic tone at its pitch. The
algorithm tests need librosa (the worker's `ml` extra) and skip without it;
the import-isolation tests need nothing and always run.
"""

import ast
import subprocess
import sys
import wave
from pathlib import Path

import pytest
from guitarvis_eval.dataset import TruthNote

ALIGN_PY = (
    Path(__file__).resolve().parents[1] / "src" / "guitarvis_eval" / "real" / "align.py"
)
SR = 22050

# Irregular inter-onset intervals, so no shifted copy of the rhythm lines up
# with itself, and a melody spread across the guitar's range.
_IOIS = (0.35, 0.5, 0.3, 0.6, 0.45, 0.4, 0.55, 0.38)
_PITCHES = (52, 55, 57, 59, 62, 64, 67, 69, 60, 65, 47, 50, 71, 45, 64, 57)


def melody(count: int = 24, start: float = 0.5) -> list[TruthNote]:
    notes, t = [], start
    for i in range(count):
        ioi = _IOIS[i % len(_IOIS)]
        notes.append(
            TruthNote(onset=round(t, 4), duration=ioi, midi=_PITCHES[i % 16], string=0)
        )
        t += ioi
    return notes


def write_audio(
    path: Path, notes: list[TruthNote], tail: float = 1.0, noise: float = 0.0
) -> Path:
    """`noise`: white noise, as a standard deviation on the 0.8 peak."""
    np = pytest.importorskip("numpy")
    length = max(n.onset + n.duration for n in notes) + tail
    y = np.zeros(int(length * SR))
    rng = np.random.default_rng(0)
    for n in notes:
        i0 = int(n.onset * SR)
        click = rng.uniform(-1.0, 1.0, int(0.004 * SR))
        y[i0 : i0 + click.size] += 0.6 * click
        t = np.arange(int(n.duration * SR)) / SR
        f0 = 440.0 * 2 ** ((n.midi - 69) / 12)
        tone = sum(
            a * np.sin(2 * np.pi * k * f0 * t)
            for k, a in ((1, 1.0), (2, 0.5), (3, 0.25))
        )
        tone *= np.exp(-t / 0.5)
        end = min(i0 + tone.size, y.size)
        y[i0:end] += 0.5 * tone[: end - i0]
    y = y / np.max(np.abs(y)) * 0.8
    if noise:
        y = y + np.random.default_rng(1).normal(0.0, noise, y.size)
        y = y / np.max(np.abs(y)) * 0.8
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes((y * 32767).astype("<i2").tobytes())
    return path


@pytest.fixture
def librosa():
    return pytest.importorskip("librosa")


def test_a_correct_annotation_passes_with_zero_offset(tmp_path, librosa):
    from guitarvis_eval.real.align import align

    notes = melody()
    result = align(notes, write_audio(tmp_path / "a.wav", notes))
    assert abs(result.offset_s) <= 0.03
    assert abs(result.drift_s) <= 0.1
    assert result.passed, result


def test_a_constant_shift_is_found(tmp_path, librosa):
    from guitarvis_eval.real.align import align

    played = melody()
    audio = write_audio(tmp_path / "a.wav", played)
    # The annotation runs 0.25 s early: add 0.25 s to it to meet the audio.
    early = [TruthNote(n.onset - 0.25, n.duration, n.midi, n.string) for n in played]
    result = align(early, audio)
    assert result.offset_s == pytest.approx(0.25, abs=0.03)
    assert result.passed, result


def test_wrong_notes_fail(tmp_path, librosa):
    from guitarvis_eval.real.align import align

    played = melody()
    audio = write_audio(tmp_path / "a.wav", played)
    wrong = [TruthNote(n.onset, n.duration, n.midi + 6, n.string) for n in played]
    result = align(wrong, audio)
    assert not result.passed, result


def test_wrong_tempo_fails(tmp_path, librosa):
    from guitarvis_eval.real.align import align

    played = melody()
    audio = write_audio(tmp_path / "a.wav", played)
    slow = [
        TruthNote(n.onset * 1.15, n.duration * 1.15, n.midi, n.string) for n in played
    ]
    result = align(slow, audio)
    assert not result.passed, result
    assert abs(result.drift_s) > 0.3, result


def scaled(notes: list[TruthNote], ratio: float, shift: float) -> list[TruthNote]:
    """The annotation's tempo off by `ratio`, and moved by `shift` seconds."""
    return [
        TruthNote(n.onset * ratio + shift, n.duration * ratio, n.midi, n.string)
        for n in notes
    ]


# The probes that fixed ALIGNMENT_PASS (see align.py's docstring).


def test_half_the_pitches_wrong_fails(tmp_path, librosa):
    """Right rhythm, every other note a tritone off: scores about 0.50, which
    must sit below the threshold."""
    from guitarvis_eval.real.align import ALIGNMENT_PASS, align

    played = melody()
    audio = write_audio(tmp_path / "a.wav", played)
    half = [
        TruthNote(n.onset, n.duration, n.midi + 6 * (i % 2), n.string)
        for i, n in enumerate(played)
    ]
    result = align(half, audio)
    assert result.score < ALIGNMENT_PASS
    assert not result.passed, result


def test_a_correct_annotation_passes_under_noise(tmp_path, librosa):
    from guitarvis_eval.real.align import align

    notes = melody()
    result = align(notes, write_audio(tmp_path / "a.wav", notes, noise=0.1))
    assert abs(result.offset_s) <= 0.03
    assert result.passed, result


def test_a_three_percent_tempo_error_fails(tmp_path, librosa):
    """Over the melody's 10.2 s, 3% slips 0.31 s: no single offset keeps much
    more than half the notes within 80 ms. That is a wrong tempo map."""
    from guitarvis_eval.real.align import align

    played = melody()
    result = align(scaled(played, 1.03, 0.0), write_audio(tmp_path / "a.wav", played))
    assert not result.passed, result
    assert result.drift_s < -0.2, result


def test_a_slow_annotation_off_by_a_shift_passes_with_negative_drift(tmp_path, librosa):
    """1% slow and 0.25 s early: the offset is positive (move it later) and
    the drift negative (the audio runs ahead), about 1% of 10.2 s."""
    from guitarvis_eval.real.align import align

    played = melody()
    audio = write_audio(tmp_path / "a.wav", played)
    result = align(scaled(played, 1.01, -0.25), audio)
    assert 0.1 < result.offset_s < 0.3, result
    assert -0.2 < result.drift_s < -0.05, result
    assert result.passed, result


def test_a_fast_annotation_off_by_a_shift_passes_with_positive_drift(tmp_path, librosa):
    """1% fast and 0.2 s late: the offset is negative, the drift positive."""
    from guitarvis_eval.real.align import align

    played = melody()
    audio = write_audio(tmp_path / "a.wav", played)
    result = align(scaled(played, 0.99, 0.2), audio)
    assert -0.25 < result.offset_s < -0.05, result
    assert 0.05 < result.drift_s < 0.2, result
    assert result.passed, result


def _imported_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_does_not_use_the_transcriber():
    """The gate must not share a method with what it gates: nothing from the
    worker at all, so nothing from its transcription stage."""
    imported = _imported_modules(ALIGN_PY)
    assert not [m for m in imported if m.startswith("guitarvis_worker")], imported
    assert "basic_pitch" not in imported


def test_imports_without_the_ml_stack():
    """librosa and numpy are imported inside functions, so `make check`, which
    lacks the ml extra, can still import the module."""
    code = (
        "import sys, guitarvis_eval.real.align as a; "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('librosa', 'numpy', 'guitarvis_worker')]; "
        "assert not bad, bad; "
        "assert 0 < a.ALIGNMENT_PASS < 1"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
