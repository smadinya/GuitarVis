"""The tab document is the contract between the pipeline and every client.

These tests pin the parts a client would break on: the version, the field
names, and the refusal to silently accept anything unexpected.
"""

import json
from pathlib import Path

import pytest
from guitarvis_core.tabdoc import (
    SCHEMA_VERSION,
    Instrument,
    Source,
    TabDocument,
    Timing,
)
from pydantic import ValidationError

FIXTURE = Path(__file__).parent / "fixtures" / "minimal.tabdoc.json"


def load_fixture() -> dict:
    return json.loads(FIXTURE.read_text())


def test_schema_version_is_one() -> None:
    assert SCHEMA_VERSION == 1


def test_a_different_schema_version_is_rejected() -> None:
    """schema_version exists so a client can refuse a document it does not
    understand. That only holds if an unrecognised version actually fails
    validation rather than being silently accepted."""
    raw = load_fixture()
    raw["schema_version"] = 99

    with pytest.raises(ValidationError, match="99"):
        TabDocument.model_validate(raw)


def test_fixture_validates() -> None:
    doc = TabDocument.model_validate(load_fixture())

    assert doc.schema_version == 1
    assert doc.source.title == "Fixture Song"
    assert len(doc.notes) == 2
    assert doc.notes[1].midi == 52
    assert doc.notes[1].string == 2
    assert doc.notes[1].fret == 2


def test_round_trip_is_lossless() -> None:
    raw = load_fixture()

    doc = TabDocument.model_validate(raw)
    again = json.loads(doc.model_dump_json())

    assert again == raw


def test_unknown_fields_are_rejected() -> None:
    raw = load_fixture()
    raw["notes"][0]["vibrato"] = True

    with pytest.raises(ValidationError):
        TabDocument.model_validate(raw)


def test_confidence_outside_zero_to_one_is_rejected() -> None:
    raw = load_fixture()
    raw["notes"][0]["confidence"] = 1.4

    with pytest.raises(ValidationError):
        TabDocument.model_validate(raw)


def test_loudness_is_optional() -> None:
    raw = load_fixture()
    del raw["notes"][0]["loudness"]

    assert TabDocument.model_validate(raw).notes[0].loudness is None


def test_loudness_round_trips() -> None:
    raw = load_fixture()
    raw["notes"][0]["loudness"] = 0.42

    assert TabDocument.model_validate(raw).notes[0].loudness == 0.42


@pytest.mark.parametrize("value", [-0.1, 1.2])
def test_loudness_outside_zero_to_one_is_rejected(value: float) -> None:
    raw = load_fixture()
    raw["notes"][0]["loudness"] = value

    with pytest.raises(ValidationError):
        TabDocument.model_validate(raw)


def test_optional_tracks_default_to_empty() -> None:
    """A degraded job omits tracks; it must not have to send empty scaffolding."""
    raw = load_fixture()
    del raw["chords"]
    del raw["sections"]

    doc = TabDocument.model_validate(raw)

    assert doc.chords == []
    assert doc.sections == []


def test_document_defaults_to_no_warnings() -> None:
    doc = TabDocument(
        source=Source(title="t", duration_sec=1.0, audio_url="file:///t.wav"),
        instrument=Instrument(),
        timing=Timing(),
    )
    assert doc.warnings == []


def test_warnings_round_trip() -> None:
    doc = TabDocument(
        source=Source(title="t", duration_sec=1.0, audio_url="file:///t.wav"),
        instrument=Instrument(),
        timing=Timing(),
        warnings=["used the 4-stem fallback"],
    )
    assert TabDocument.model_validate_json(doc.model_dump_json()).warnings == [
        "used the 4-stem fallback"
    ]


def test_a_strummed_passage_round_trips() -> None:
    raw = load_fixture()
    raw["strummed"] = [
        {
            "t": 0.0,
            "dur": 2.0,
            "shapes": [
                {
                    "t": 0.0,
                    "dur": 2.0,
                    "frets": [0, 2, 2, 0, 0, None],
                    "strums": [{"t": 0.0, "note_ids": ["n_0000", "n_0001"]}],
                }
            ],
        }
    ]
    assert json.loads(TabDocument.model_validate(raw).model_dump_json()) == raw


def test_a_document_without_strummed_still_reads() -> None:
    raw = load_fixture()
    del raw["strummed"]
    assert TabDocument.model_validate(raw).strummed == []


def test_a_fret_is_not_negative_but_may_be_null() -> None:
    raw = load_fixture()
    shape = {"t": 0.0, "dur": 1.0, "strums": []}
    raw["strummed"] = [
        {"t": 0.0, "dur": 1.0, "shapes": [{**shape, "frets": [0, None]}]}
    ]
    assert TabDocument.model_validate(raw).strummed[0].shapes[0].frets == [0, None]

    raw["strummed"][0]["shapes"][0]["frets"] = [-1, None]
    with pytest.raises(ValidationError):
        TabDocument.model_validate(raw)
