"""Published tab as truth: strings and frets kept, beats converted to seconds."""

import json
from pathlib import Path

import pytest
from guitarvis_eval.real.annotation import read_annotation
from guitarvis_eval.real.tabimport import (
    ImportedTab,
    TabImportError,
    import_guitarpro,
    import_musicxml,
    to_annotation_json,
)

TUNING_XML = "".join(
    f"<staff-tuning line='{i + 1}'><tuning-step>{s}</tuning-step>"
    f"<tuning-octave>{o}</tuning-octave></staff-tuning>"
    for i, (s, o) in enumerate(
        [("E", 2), ("A", 2), ("D", 3), ("G", 3), ("B", 3), ("E", 4)]
    )
)


def tab_note(string, fret, step, octave, divisions_dur=1, tie=None, chord=False):
    ties = "".join(f"<tie type='{t}'/>" for t in (tie or []))
    return (
        f"<note>{'<chord/>' if chord else ''}"
        f"<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{divisions_dur}</duration>{ties}"
        f"<notations><technical><string>{string}</string><fret>{fret}</fret>"
        f"</technical></notations></note>"
    )


def rest(dur):
    return f"<note><rest/><duration>{dur}</duration></note>"


def measure(number, body, tempo=None, extra_attrs=""):
    sound = f"<direction><sound tempo='{tempo}'/></direction>" if tempo else ""
    attrs = (
        "<attributes><divisions>1</divisions>"
        f"<staff-details><staff-lines>6</staff-lines>{TUNING_XML}{extra_attrs}"
        "</staff-details></attributes>"
        if number == 1
        else ""
    )
    return f"<measure number='{number}'>{attrs}{sound}{body}</measure>"


def write_xml(tmp_path: Path, measures: str) -> Path:
    path = tmp_path / "score.musicxml"
    path.write_text(
        "<?xml version='1.0'?><score-partwise><part-list>"
        "<score-part id='P1'/></part-list>"
        f"<part id='P1'>{measures}</part>"
        "</score-partwise>"
    )
    return path


def test_beats_become_seconds_through_the_tempo_map(tmp_path):
    # 4/4, one division per quarter. Bar 1 at 120 bpm: a rest on beat 1, a
    # quarter on beat 2 (0.5 s). Bar 2 at 60 bpm: a quarter on beat 2 starts
    # 2 s (bar 1) + 1 s = 3.0 s.
    bar1 = measure(1, rest(1) + tab_note(1, 0, "E", 4) + rest(2), tempo=120)
    bar2 = measure(2, rest(1) + tab_note(1, 1, "F", 4) + rest(2), tempo=60)
    tab = import_musicxml(write_xml(tmp_path, bar1 + bar2), start_bar=1, end_bar=2)
    onsets = [(n.onset, n.duration) for n in tab.notes]
    assert onsets == [(pytest.approx(0.5), pytest.approx(0.5)), (3.0, 1.0)]
    assert "tempo from score" in tab.tempo_map_note


def test_string_and_fret_come_from_the_tab_not_the_pitch(tmp_path):
    # E4 (MIDI 64) as open high E, then as fret 5 on the B string.
    body = tab_note(1, 0, "E", 4) + tab_note(2, 5, "E", 4)
    tab = import_musicxml(
        write_xml(tmp_path, measure(1, body + rest(2), tempo=120)),
        start_bar=1,
        end_bar=1,
    )
    assert [(n.midi, n.string, n.fret) for n in tab.notes] == [
        (64, 5, 0),
        (64, 4, 5),
    ]


def test_string_numbering_matches_tabdoc(tmp_path):
    # MusicXML string 6 is the low E: tabdoc string 0.
    body = tab_note(6, 0, "E", 2) + tab_note(1, 0, "E", 4)
    tab = import_musicxml(
        write_xml(tmp_path, measure(1, body + rest(2), tempo=120)),
        start_bar=1,
        end_bar=1,
    )
    assert [(n.string, n.midi) for n in tab.notes] == [(0, 40), (5, 64)]
    assert tab.tuning == ["E2", "A2", "D3", "G3", "B3", "E4"]


def test_tied_notes_merge_into_one_duration(tmp_path):
    bar1 = measure(1, rest(3) + tab_note(1, 0, "E", 4, tie=["start"]), tempo=120)
    bar2 = measure(2, tab_note(1, 0, "E", 4, divisions_dur=2, tie=["stop"]) + rest(2))
    tab = import_musicxml(write_xml(tmp_path, bar1 + bar2), start_bar=1, end_bar=2)
    assert len(tab.notes) == 1
    assert tab.notes[0].onset == pytest.approx(1.5)
    assert tab.notes[0].duration == pytest.approx(1.5)  # 3 quarters at 120 bpm


def test_musicxml_a_capo_is_refused(tmp_path):
    # v1 imports capo-free tabs only (spec 016: standard tuning). Which fret
    # convention a capo'd tab uses is left to a later spec.
    path = write_xml(
        tmp_path,
        measure(1, tab_note(2, 3, "D", 4) + rest(3), tempo=120,
                extra_attrs="<capo>2</capo>"),
    )  # fmt: skip
    with pytest.raises(TabImportError, match="capo"):
        import_musicxml(path, start_bar=1, end_bar=1)
    plain = import_musicxml(
        write_xml(tmp_path, measure(1, tab_note(2, 3, "D", 4) + rest(3), tempo=120,
                                    extra_attrs="<capo>0</capo>")),
        start_bar=1, end_bar=1,
    )  # fmt: skip
    assert plain.capo == 0
    assert to_annotation_json(plain, window_start=0.0)["capo"] == 0


def test_bar_selection_is_inclusive_and_seconds_start_at_the_region(tmp_path):
    bars = "".join(
        measure(i, tab_note(1, i, "E", 4) + rest(3), tempo=120 if i == 1 else None)
        for i in (1, 2, 3)
    )
    tab = import_musicxml(write_xml(tmp_path, bars), start_bar=2, end_bar=3)
    assert [n.fret for n in tab.notes] == [2, 3]
    assert [n.onset for n in tab.notes] == [0.0, 2.0]


def test_chord_symbols_become_chords_and_absent_ones_do_not(tmp_path):
    harmony = (
        "<harmony><root><root-step>A</root-step></root>"
        "<kind text='m'>minor</kind></harmony>"
    )
    body = harmony + tab_note(1, 0, "E", 4) + rest(3)
    tab = import_musicxml(
        write_xml(tmp_path, measure(1, body, tempo=120)), start_bar=1, end_bar=1
    )
    assert [(c.start, c.end, c.label) for c in tab.chords] == [(0.0, 2.0, "Am")]
    plain = import_musicxml(
        write_xml(tmp_path, measure(1, tab_note(1, 0, "E", 4) + rest(3), tempo=120)),
        start_bar=1,
        end_bar=1,
    )
    assert plain.chords == []


def test_no_tempo_is_refused(tmp_path):
    with pytest.raises(TabImportError, match="tempo"):
        import_musicxml(
            write_xml(tmp_path, measure(1, tab_note(1, 0, "E", 4) + rest(3))),
            start_bar=1,
            end_bar=1,
        )


def test_window_start_shifts_onsets_so_the_window_begins_at_zero():
    from guitarvis_eval.dataset import TruthChord
    from guitarvis_eval.real.tabimport import ImportedNote

    tab = ImportedTab(
        notes=[
            ImportedNote(onset=0.5, duration=0.5, midi=64, string=5, fret=0),
            ImportedNote(onset=3.0, duration=1.0, midi=64, string=5, fret=0),
        ],
        chords=[TruthChord(start=2.0, end=6.0, label="Am")],
        tuning=["E2", "A2", "D3", "G3", "B3", "E4"],
        tempo_map_note="tempo from score, no swing",
    )
    doc = to_annotation_json(tab, window_start=2.0)
    # The note before the window cannot be placed in it and is dropped.
    assert [n["onset"] for n in doc["notes"]] == [1.0]
    assert doc["chords"] == [{"start": 0.0, "end": 4.0, "label": "Am"}]


def test_output_round_trips_through_read_annotation(tmp_path):
    body = tab_note(2, 5, "E", 4) + tab_note(6, 3, "G", 2) + rest(2)
    tab = import_musicxml(
        write_xml(tmp_path, measure(1, body, tempo=120)), start_bar=1, end_bar=1
    )
    out = tmp_path / "ann.json"
    out.write_text(json.dumps(to_annotation_json(tab, window_start=0.0)))
    excerpt = read_annotation(
        out, excerpt_id="R01", cell_label="electric-clean", duration=10.0
    )
    assert [(n.midi, n.string) for n in excerpt.notes] == [(64, 4), (43, 0)] or [
        (n.midi, n.string) for n in excerpt.notes
    ] == [(43, 0), (64, 4)]


def build_gp5(path: Path, capo: int = 0):
    gp = pytest.importorskip("guitarpro")
    m = gp.models
    song = m.Song()
    song.tempo = 120
    track = song.tracks[0]
    song.newMeasure()  # a second bar
    track = song.tracks[0]
    track.offset = capo

    def beat_at(voice, start, value, status):
        beat = m.Beat(voice)
        beat.start = start
        beat.duration = m.Duration(value=value)
        beat.status = status
        return beat

    for index, (string, fret, tempo) in enumerate([(2, 3, None), (1, 0, 60)]):
        measure_ = track.measures[index]
        voice = measure_.voices[0]
        t0 = measure_.header.start
        # rest, the note on beat 2, a half-note rest: a full 4/4 bar. Guitar
        # Pro stores durations, not starts, so the bar has to be filled.
        first = beat_at(voice, t0, 4, m.BeatStatus.rest)
        beat = beat_at(voice, t0 + 960, 4, m.BeatStatus.normal)
        tail = beat_at(voice, t0 + 1920, 2, m.BeatStatus.rest)
        note = m.Note(beat)
        note.string, note.value, note.type = string, fret, m.NoteType.normal
        beat.notes.append(note)
        if tempo:
            first.effect.mixTableChange = m.MixTableChange()
            first.effect.mixTableChange.tempo = m.MixTableItem(value=tempo)
        voice.beats = [first, beat, tail]
    gp.write(song, str(path))


def test_guitar_pro_tempo_strings_and_frets(tmp_path):
    path = tmp_path / "tiny.gp5"
    build_gp5(path)
    tab = import_guitarpro(path, track=0, start_bar=1, end_bar=2)
    # bar 1 at 120 bpm: beat 2 = 0.5 s. bar 2 at 60 bpm starts at 2.0 s,
    # beat 2 at 3.0 s.
    assert [(n.string, n.fret, n.midi) for n in tab.notes] == [(4, 3, 62), (5, 0, 64)]
    assert [n.onset for n in tab.notes] == [pytest.approx(0.5), pytest.approx(3.0)]
    assert tab.capo == 0
    assert tab.tuning == ["E2", "A2", "D3", "G3", "B3", "E4"]


def test_guitar_pro_a_capo_is_refused(tmp_path):
    # Guitar Pro frets count from the capo; v1 refuses rather than guess.
    path = tmp_path / "capo.gp5"
    build_gp5(path, capo=2)
    with pytest.raises(TabImportError, match="capo"):
        import_guitarpro(path, track=0, start_bar=1, end_bar=2)


def repeat_bar(number, direction="forward"):
    return (
        f"<barline location='{'left' if direction == 'forward' else 'right'}'>"
        f"<repeat direction='{direction}'/></barline>"
    )


def test_musicxml_repeats_in_the_selected_bars_are_refused_unless_allowed(tmp_path):
    bar1 = measure(1, tab_note(1, 0, "E", 4) + rest(3) + repeat_bar(1, "backward"), 120)
    bar2 = measure(2, tab_note(1, 1, "F", 4) + rest(3))
    path = write_xml(tmp_path, bar1 + bar2)
    with pytest.raises(TabImportError, match="repeat"):
        import_musicxml(path, start_bar=1, end_bar=2)
    tab = import_musicxml(path, start_bar=1, end_bar=2, allow_repeats=True)
    assert tab.repeats == 1
    assert "1 repeat sign(s) in selected bars, not unrolled" in tab.tempo_map_note
    # A repeat outside the selected bars does not count.
    clean = import_musicxml(path, start_bar=2, end_bar=2)
    assert clean.repeats == 0
    assert "repeat" not in clean.tempo_map_note


def test_musicxml_a_jump_counts_as_a_repeat(tmp_path):
    bar1 = measure(1, tab_note(1, 0, "E", 4) + rest(3), 120)
    bar2 = measure(2, "<direction><sound dacapo='yes'/></direction>" + rest(4))
    with pytest.raises(TabImportError, match="repeat"):
        import_musicxml(write_xml(tmp_path, bar1 + bar2), start_bar=1, end_bar=2)


def test_a_note_tied_in_from_before_the_region_has_no_onset_in_it(tmp_path):
    bar1 = measure(1, rest(3) + tab_note(1, 0, "E", 4, tie=["start"]), tempo=120)
    bar2 = measure(
        2,
        tab_note(1, 0, "E", 4, divisions_dur=2, tie=["stop"])
        + tab_note(1, 1, "F", 4)
        + rest(1),
    )
    path = write_xml(tmp_path, bar1 + bar2)
    tab = import_musicxml(path, start_bar=2, end_bar=2)
    assert [(n.fret, n.onset) for n in tab.notes] == [(1, 1.0)]


def test_musicxml_refuses_a_four_string_part(tmp_path):
    four = "".join(
        f"<staff-tuning line='{i + 1}'><tuning-step>{s}</tuning-step>"
        f"<tuning-octave>{o}</tuning-octave></staff-tuning>"
        for i, (s, o) in enumerate([("E", 1), ("A", 1), ("D", 2), ("G", 2)])
    )
    body = (
        "<measure number='1'><attributes><divisions>1</divisions><staff-details>"
        f"<staff-lines>4</staff-lines>{four}</staff-details></attributes>"
        "<direction><sound tempo='120'/></direction>"
        + tab_note(4, 0, "E", 1)
        + rest(3)
        + "</measure>"
    )
    with pytest.raises(TabImportError, match="standard"):
        import_musicxml(write_xml(tmp_path, body), start_bar=1, end_bar=1)
    # Four lines and no staff-tuning at all is refused as well.
    bare = body.replace(four, "")
    with pytest.raises(TabImportError, match="4-string"):
        import_musicxml(write_xml(tmp_path, bare), start_bar=1, end_bar=1)


def test_musicxml_refuses_drop_d(tmp_path):
    drop_d = TUNING_XML.replace(
        "<tuning-step>E</tuning-step><tuning-octave>2</tuning-octave>",
        "<tuning-step>D</tuning-step><tuning-octave>2</tuning-octave>",
        1,
    )
    body = measure(1, tab_note(1, 0, "E", 4) + rest(3), tempo=120).replace(
        TUNING_XML, drop_d
    )
    with pytest.raises(TabImportError, match="standard"):
        import_musicxml(write_xml(tmp_path, body), start_bar=1, end_bar=1)


def test_guitar_pro_repeats_are_refused_unless_allowed(tmp_path):
    gp = pytest.importorskip("guitarpro")
    path = tmp_path / "rep.gp5"
    build_gp5(path)
    song = gp.parse(str(path))
    song.measureHeaders[0].isRepeatOpen = True
    song.measureHeaders[1].repeatClose = 1
    gp.write(song, str(path))
    with pytest.raises(TabImportError, match="repeat"):
        import_guitarpro(path, track=0, start_bar=1, end_bar=2)
    tab = import_guitarpro(path, track=0, start_bar=1, end_bar=2, allow_repeats=True)
    assert tab.repeats == 2
    assert "2 repeat sign(s) in selected bars, not unrolled" in tab.tempo_map_note
    assert (
        import_guitarpro(
            path, track=0, start_bar=1, end_bar=1, allow_repeats=True
        ).repeats
        == 1
    )


def test_guitar_pro_refuses_drop_d_and_non_six_string_tracks(tmp_path):
    gp = pytest.importorskip("guitarpro")
    path = tmp_path / "drop.gp5"
    build_gp5(path)
    song = gp.parse(str(path))
    song.tracks[0].strings[-1].value = 38  # low E tuned down to D
    gp.write(song, str(path))
    with pytest.raises(TabImportError, match="standard"):
        import_guitarpro(path, track=0, start_bar=1, end_bar=2)
    song.tracks[0].strings = song.tracks[0].strings[:4]
    gp.write(song, str(path))
    with pytest.raises(TabImportError, match="standard"):
        import_guitarpro(path, track=0, start_bar=1, end_bar=2)
