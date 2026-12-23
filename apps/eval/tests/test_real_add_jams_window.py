"""`real-add --jams` needs a window that starts at 0: JAMS times are file-relative."""

from pathlib import Path

from guitarset_fixture import write_jams
from guitarvis_eval.real import add
from real_fixtures import CELL, make_committed, write_wav


def test_jams_with_a_nonzero_window_start_is_refused(tmp_path: Path, capsys):
    committed = make_committed(tmp_path)
    jams = write_jams(tmp_path, "secret-jams", notes=[(0.5, 0.5, 40, 0)])
    src = tmp_path / "my-secret-recording.wav"
    write_wav(src, 6.0)
    code = add.main([
        "--id", "E1", "--song", "S1", "--audio", str(src), "--jams", str(jams),
        "--cell", CELL, "--window", "1", "5", "--tier", "open", "--split", "dev",
        "--url", "https://example.org/x.wav", "--md5", "0" * 32,
        "--license", "CC BY 4.0", "--attribution", "A. Author",
        "--origin", "EGSet12 JAMS",
        "--real-dir", str(tmp_path / "real"),
        "--committed-dir", str(committed),
    ])  # fmt: skip
    out = capsys.readouterr()
    assert code == 1
    assert "must start at 0" in out.err
    assert "secret" not in out.out + out.err
    assert not (tmp_path / "real").exists()
