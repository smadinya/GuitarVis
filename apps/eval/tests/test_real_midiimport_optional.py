"""midiimport imports without mido; reading MIDI then says how to get it."""

import importlib
import sys

import pytest


def test_import_midi_without_mido_raises_a_clear_error(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "mido", None)
    from guitarvis_eval.real import add, midiimport

    midiimport = importlib.reload(midiimport)
    assert add.main is not None
    with pytest.raises(midiimport.MidiImportError, match="uv sync --extra real"):
        midiimport.import_midi(tmp_path / "x.mid")
