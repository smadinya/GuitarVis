"""Real-set results: tier grouping, redaction of local rows, separation gaps.

A `local` row is a commercial song. What leaves this module for it is its
opaque id and numbers, nothing a person could read a song out of.
"""

from collections.abc import Sequence

from guitarvis_eval.real.manifest import Row
from guitarvis_eval.runner import ExcerptScore


def group_by_tier(
    scores: Sequence[ExcerptScore], rows: Sequence[Row]
) -> dict[str, list[ExcerptScore]]:
    """Scores by licence tier. A tier with no scored excerpt is absent, so a
    reader sees "not measured" rather than a zero."""
    tier_of = {row.id: row.tier for row in rows}
    groups: dict[str, list[ExcerptScore]] = {}
    for score in scores:
        groups.setdefault(tier_of[score.name], []).append(score)
    return groups


def redact(score_dict: dict[str, object], row: Row) -> dict[str, object]:
    """Open and own rows pass whole, with their tier. A local row keeps its id
    and its numbers, and drops every string, whatever it was."""
    if row.tier != "local":
        return {"id": row.id, **score_dict, "tier": row.tier}
    return {"id": row.id, "tier": row.tier, **_numbers(score_dict, skip={"name"})}


def _numbers(value: dict[str, object], skip: set[str]) -> dict[str, object]:
    out: dict[str, object] = {}
    for key, item in value.items():
        if key in skip or isinstance(item, str):
            continue
        out[key] = _numbers(item, set()) if isinstance(item, dict) else item
    return out


def separation_gaps(
    scores: Sequence[ExcerptScore], rows: Sequence[Row]
) -> list[dict[str, object]]:
    """Note-F1 of a full-mix excerpt minus its solo pair's. Only where both
    were scored: with no pair, or an unscored partner, there is no figure."""
    by_id = {score.name: score for score in scores}
    gaps: list[dict[str, object]] = []
    for row in rows:
        if row.pair is None:
            continue
        mix, solo = by_id.get(row.id), by_id.get(row.pair)
        if mix is None or solo is None or mix.notes is None or solo.notes is None:
            continue
        mix_f1, solo_f1 = mix.notes.f1, solo.notes.f1
        if mix_f1 is None or solo_f1 is None:
            continue
        gaps.append(
            {
                "id": row.id,
                "pair": row.pair,
                "note_f1_separated": mix_f1,
                "note_f1_solo": solo_f1,
                "note_f1_gap": mix_f1 - solo_f1,
            }
        )
    return gaps
