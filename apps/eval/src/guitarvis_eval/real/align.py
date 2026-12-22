"""The alignment gate (spec 016): does an annotation describe this audio?

Independent of the transcriber under test. Nothing here comes from the worker;
the method is signal processing only, so a gate that passed an excerpt cannot
share a blind spot with the model it then measures.

1. **Global offset.** The audio's onset-strength envelope is cross-correlated
   with an impulse train at the truth onsets, over lags of up to
   `MAX_OFFSET_S` either way. `offset_s` is what to add to the annotation's
   times to meet the audio.
2. **Score.** The share of truth notes, after the offset, that have an audio
   onset within `ONSET_TOLERANCE_S` *and* whose pitch class sounds there (its
   chroma bin reaches `PITCH_PRESENT` of the loudest bin just after the
   onset). The pitch half is what fails a wrong section played in the same
   rhythm; onsets alone would pass it.
3. **Drift.** Subsequence chroma DTW between the audio and a chroma rendered
   from the offset annotation. A line fitted to the path gives the tempo
   ratio; `drift_s` is how far the annotation has slid from the audio by its
   last note (negative: the audio runs ahead). Drift is reported for the
   reviewer. It does not decide `passed`: a wrong tempo map already fails the
   score, and on a wrong section the DTW path means nothing.

`ALIGNMENT_PASS` was fixed from the synthetic cases in
`apps/eval/tests/test_real_align.py` (librosa 0.11) before any real excerpt
was scored. Every row below is a test:

    case                                  score   offset_s  drift_s
    correct                                1.00     0.012    -0.009
    correct, white noise sd 0.1            1.00     0.023    -0.035
    annotation 0.25 s early                1.00     0.255    -0.012
    1% slow, 0.25 s early                  1.00     0.197    -0.118
    1% fast, 0.2 s late                    1.00    -0.128    +0.095
    every other note a tritone wrong       0.50       -         -
    tempo x1.03                            0.04       -      -0.28
    wrong notes, same clicks               0.00       -         -
    tempo x1.15                            0.00       -      -1.40

Untested probes: tempo x1.02 scores 0.54 to 0.71 depending on the shift;
x1.05 0.00; x1.08 0.04.

The threshold is **0.65**: inside the gap between the passing cases (1.00)
and the half-wrong case (0.50), and clear of it, so that an annotation half
wrong in pitch fails. The gate errs toward rejecting: a spot-check follows
it, and a false pass puts wrong truth into the set, while a false rejection
only costs an excerpt. Real audio will score lower than clean synthesis
(detector misses, bends, ringing strings, a mix), and some good excerpts may
fall short; that is the accepted price. A tempo map 3% wrong fails: over ten
seconds it slips 0.3 s, and no single offset keeps the notes within 80 ms.
Changing the threshold needs a new spec.

What this gate cannot see: a wrong fret with the right pitch (see the spec's
Risks).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from guitarvis_eval.dataset import TruthNote

ALIGNMENT_PASS = 0.65
ONSET_TOLERANCE_S = 0.08
PITCH_PRESENT = 0.5
MAX_OFFSET_S = 2.0

_SR = 22050
_ONSET_HOP = 256  # ~12 ms: fine enough for the offset
_CHROMA_HOP = 512
_PITCH_LOOK_S = (0.03, 0.15)  # the chroma window after an onset


@dataclass(frozen=True)
class Alignment:
    score: float
    offset_s: float
    drift_s: float
    passed: bool


def align(notes: Sequence[TruthNote], audio: Path) -> Alignment:
    """Align `notes` (seconds from the excerpt's start) to the audio file."""
    import librosa
    import numpy as np

    if not notes:
        return Alignment(score=0.0, offset_s=0.0, drift_s=0.0, passed=False)
    y, _ = librosa.load(str(audio), sr=_SR, mono=True)
    sr = _SR

    envelope = librosa.onset.onset_strength(y=y, sr=sr, hop_length=_ONSET_HOP)
    offset = _global_offset(np, notes, envelope, sr)
    audio_onsets = librosa.onset.onset_detect(
        onset_envelope=envelope, sr=sr, hop_length=_ONSET_HOP, units="time"
    )
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=_CHROMA_HOP)

    score = _score(np, notes, offset, audio_onsets, chroma, sr)
    drift = _drift(np, librosa, notes, offset, chroma, sr)
    return Alignment(
        score=round(score, 4),
        offset_s=round(offset, 4),
        drift_s=round(drift, 4),
        passed=score >= ALIGNMENT_PASS,
    )


def _global_offset(
    np: Any, notes: Sequence[TruthNote], envelope: Any, sr: int
) -> float:
    frame_s = _ONSET_HOP / sr
    strength = np.maximum(envelope - np.median(envelope), 0.0)
    # Widen each peak by a frame so a one-frame disagreement still counts.
    padded = np.pad(strength, 1)
    strength = np.maximum.reduce([padded[:-2], padded[1:-1], padded[2:]])
    frames = np.unique(np.round([n.onset / frame_s for n in notes]).astype(int))
    max_lag = round(MAX_OFFSET_S / frame_s)
    best_lag, best = 0, -1.0
    for lag in range(-max_lag, max_lag + 1):
        at = frames + lag
        at = at[(at >= 0) & (at < strength.size)]
        total = float(strength[at].sum())
        # Ties go to the smaller shift.
        if total > best or (total == best and abs(lag) < abs(best_lag)):
            best_lag, best = lag, total
    return float(best_lag * frame_s)


def _score(
    np: Any,
    notes: Sequence[TruthNote],
    offset: float,
    audio_onsets: Any,
    chroma: Any,
    sr: int,
) -> float:
    frame_s = _CHROMA_HOP / sr
    hits = 0
    for n in notes:
        t = n.onset + offset
        if (
            audio_onsets.size == 0
            or np.min(np.abs(audio_onsets - t)) > ONSET_TOLERANCE_S
        ):
            continue
        lo = int((t + _PITCH_LOOK_S[0]) / frame_s)
        hi = int((t + min(_PITCH_LOOK_S[1], n.duration)) / frame_s) + 1
        window = chroma[:, max(lo, 0) : min(hi, chroma.shape[1])]
        if window.shape[1] == 0:
            continue
        profile = window.mean(axis=1)
        peak = float(profile.max())
        if peak > 0 and profile[n.midi % 12] >= PITCH_PRESENT * peak:
            hits += 1
    return hits / len(notes)


def _drift(
    np: Any,
    librosa: Any,
    notes: Sequence[TruthNote],
    offset: float,
    chroma: Any,
    sr: int,
) -> float:
    frame_s = _CHROMA_HOP / sr
    expected = np.zeros_like(chroma)
    for n in notes:
        lo = max(int((n.onset + offset) / frame_s), 0)
        hi = min(int((n.onset + offset + n.duration) / frame_s) + 1, expected.shape[1])
        if lo < hi:
            expected[n.midi % 12, lo:hi] = 1.0
    span = np.nonzero(expected.any(axis=0))[0]
    if span.size < 2:
        return 0.0
    first, last = int(span[0]), int(span[-1]) + 1
    # Silence has no direction; a floor keeps the cosine defined.
    truth = expected[:, first:last] + 1e-3
    heard = chroma + 1e-3
    # Subsequence DTW: the rendered annotation may start and end anywhere in
    # the audio, so lead-in and tail silence do not bend the path.
    _, path = librosa.sequence.dtw(X=truth, Y=heard, metric="cosine", subseq=True)
    path = path[::-1]
    slope, _ = np.polyfit(path[:, 0].astype(float), path[:, 1].astype(float), 1)
    length = (last - first) * frame_s
    return float((slope - 1.0) * length)
