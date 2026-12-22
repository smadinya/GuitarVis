"""Scores one excerpt at a time and adds the scores up.

Stages arrive by injection, as they do in the worker's pipeline, so every
path through here is testable with stubs and no audio.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from guitarvis_core.contracts import (
    FretboardMapper,
    NoteEvent,
    Separator,
    StructureAnalyzer,
    TabNote,
    Transcriber,
)
from guitarvis_core.tabdoc import STANDARD_TUNING
from guitarvis_worker.strumming import hold_shapes

from guitarvis_eval.calibration import (
    BANDS,
    ConfidenceBands,
    chord_bands,
    confidence_bands,
)
from guitarvis_eval.dataset import Excerpt
from guitarvis_eval.metrics import (
    NoteCounts,
    Overlaps,
    Tally,
    chord_tally,
    match_notes,
    oracle_string_tally,
    same_string_overlaps,
)
from guitarvis_eval.strumming import StrummingScore, score_strumming


@dataclass(frozen=True)
class ExcerptScore:
    name: str
    style: str
    strings: Tally  # the mapper's string accuracy
    baseline_strings: Tally | None = None  # oracle mode only
    notes: NoteCounts | None = None  # full mode only
    chords: Tally | None = None  # full mode only
    confidence: ConfidenceBands | None = None  # full mode only
    chord_confidence: ConfidenceBands | None = None  # full mode only
    overlaps: Overlaps | None = None  # the mapper's placed notes
    baseline_overlaps: Overlaps | None = None  # oracle mode only
    strumming: StrummingScore | None = None  # the placed notes, once held


def score_oracle(
    excerpt: Excerpt, mapper: FretboardMapper, baseline: FretboardMapper
) -> ExcerptScore:
    """Ground-truth pitches in, so string accuracy measures stage 4 alone."""
    events = [
        NoteEvent(onset=n.onset, duration=n.duration, midi=n.midi, confidence=1.0)
        for n in excerpt.notes
    ]
    placed = mapper.assign(events, STANDARD_TUNING).notes
    baseline_placed = baseline.assign(events, STANDARD_TUNING).notes
    result = hold_shapes(placed, len(STANDARD_TUNING))
    return ExcerptScore(
        name=excerpt.name,
        style=excerpt.style,
        strings=oracle_string_tally(excerpt.notes, placed),
        baseline_strings=oracle_string_tally(excerpt.notes, baseline_placed),
        overlaps=same_string_overlaps(placed),
        baseline_overlaps=same_string_overlaps(baseline_placed),
        strumming=score_strumming(
            excerpt, placed, result, oracle_string_tally(excerpt.notes, result.notes)
        ),
    )


def score_full(
    excerpt: Excerpt,
    audio: Path,
    *,
    transcriber: Transcriber,
    analyzer: StructureAnalyzer | None,
    mapper: FretboardMapper,
    separator: Separator | None = None,
) -> ExcerptScore:
    """Audio in. Without a separator — GuitarSet is already solo guitar — the
    recording is passed as both stem and mix. With one, the transcriber reads
    the isolated stem and the analyzer gets (stem, mix), as in production.

    Note F1 scores the transcriber's own output, before the mapper drops
    anything, so it moves only when transcription does. String accuracy
    scores the notes the mapper placed, over those matching the truth.
    The confidence bands tally the transcriber's notes too, for the same
    reason: they calibrate what the transcriber's confidence means. The
    chord bands do the same for the analyzer's.

    Without an analyzer there are no chords to score: `chords` and
    `chord_confidence` stay None. The sweep runs this way, because tuning
    stages 2 and 4 has no use for chords and the analyzer is slow.
    """
    stem = separator.isolate(audio).stem_path if separator is not None else audio
    events = transcriber.transcribe(stem)
    heard = match_notes(excerpt.notes, events)
    placed = mapper.assign(events, STANDARD_TUNING).notes
    pairs = match_notes(excerpt.notes, placed)
    # Holding changes no onset, pitch or index, so the pairs still stand.
    result = hold_shapes(placed, len(STANDARD_TUNING))
    structure = analyzer.analyze(stem, audio) if analyzer is not None else None
    return ExcerptScore(
        name=excerpt.name,
        style=excerpt.style,
        strings=_paired_strings(excerpt, placed, pairs),
        notes=NoteCounts(
            matched=len(heard), truth=len(excerpt.notes), estimated=len(events)
        ),
        chords=(
            chord_tally(excerpt.chords, structure.chords, excerpt.duration)
            if structure is not None
            else None
        ),
        confidence=confidence_bands(events, {e for _, e in heard}),
        chord_confidence=(
            chord_bands(excerpt.chords, structure.chords, excerpt.duration)
            if structure is not None
            else None
        ),
        overlaps=same_string_overlaps(placed),
        strumming=score_strumming(
            excerpt, placed, result, _paired_strings(excerpt, result.notes, pairs)
        ),
    )


def _paired_strings(
    excerpt: Excerpt, notes: Sequence[TabNote], pairs: Sequence[tuple[int, int]]
) -> Tally:
    return Tally(
        correct=sum(excerpt.notes[t].string == notes[e].string for t, e in pairs),
        total=len(pairs),
    )


def summarize(scores: Sequence[ExcerptScore]) -> dict[str, object]:
    """Totals overall ("all") and per style ("comp", "solo"). Counts are
    summed before dividing, so long excerpts weigh more than short ones.
    Confidence bands appear here only: per excerpt, they are mostly empty."""
    groups: dict[str, list[ExcerptScore]] = {"all": list(scores)}
    for score in scores:
        groups.setdefault(score.style, []).append(score)
    return {
        group: _total(members, with_bands=True)
        for group, members in sorted(groups.items())
    }


def score_to_dict(score: ExcerptScore) -> dict[str, object]:
    return {"name": score.name, "style": score.style, **_total([score])}


def _total(
    scores: Sequence[ExcerptScore], *, with_bands: bool = False
) -> dict[str, object]:
    out: dict[str, object] = {
        "excerpts": len(scores),
        "string": _tally(sum((s.strings for s in scores), Tally())),
    }
    baselines = [s.baseline_strings for s in scores if s.baseline_strings is not None]
    if baselines:
        out["baseline_string"] = _tally(sum(baselines, Tally()))
    overlaps = [s.overlaps for s in scores if s.overlaps is not None]
    if overlaps:
        out["overlaps"] = _overlaps(sum(overlaps, Overlaps()))
    baseline_overlaps = [
        s.baseline_overlaps for s in scores if s.baseline_overlaps is not None
    ]
    if baseline_overlaps:
        out["baseline_overlaps"] = _overlaps(sum(baseline_overlaps, Overlaps()))
    strumming = [s.strumming for s in scores if s.strumming is not None]
    if strumming:
        out["strumming"] = _strumming(sum(strumming, StrummingScore()))
    counts = [s.notes for s in scores if s.notes is not None]
    if counts:
        notes = sum(counts, NoteCounts())
        out["note"] = {
            "matched": notes.matched,
            "truth": notes.truth,
            "estimated": notes.estimated,
            "precision": notes.precision,
            "recall": notes.recall,
            "f1": notes.f1,
        }
    chords = [s.chords for s in scores if s.chords is not None]
    if chords:
        out["chord"] = _tally(sum(chords, Tally()))
    bands = [s.confidence for s in scores if s.confidence is not None]
    if with_bands and bands:
        out["precision_by_confidence"] = _bands(sum(bands, ConfidenceBands()))
    chord_bands = [s.chord_confidence for s in scores if s.chord_confidence]
    if with_bands and chord_bands:
        out["chord_precision_by_confidence"] = _bands(
            sum(chord_bands, ConfidenceBands())
        )
    return out


def _bands(bands: ConfidenceBands) -> dict[str, object]:
    """Keyed by each band's lower edge: "0.3" holds [0.3, 0.4)."""
    return {
        f"{band / BANDS:.1f}": {
            "estimated": bands.estimated[band],
            "matched": bands.matched[band],
            "precision": bands.precision(band),
        }
        for band in range(BANDS)
    }


def _overlaps(overlaps: Overlaps) -> dict[str, object]:
    return {
        "count": overlaps.count,
        "notes": overlaps.notes,
        "per_1000": overlaps.per_thousand,
    }


def _strumming(score: StrummingScore) -> dict[str, object]:
    strums, total = score.strums, score.total_sec
    return {
        "held_string": _tally(score.held),
        "switches": {
            "before": score.switches_before,
            "after": score.switches_after,
            "repeated": score.repeated,
        },
        "drawn_pitch": {
            "strums": strums,
            "own_f1": score.own_f1 / strums if strums else None,
            "drawn_f1": score.drawn_f1 / strums if strums else None,
        },
        "chord_changes": _tally(score.changes),
        "strummed": {
            "seconds": score.strummed_sec,
            "total": total,
            "share": score.strummed_sec / total if total else None,
        },
    }


def _tally(tally: Tally) -> dict[str, object]:
    return {"correct": tally.correct, "total": tally.total, "rate": tally.rate}
