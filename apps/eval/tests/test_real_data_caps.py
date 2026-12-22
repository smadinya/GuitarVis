"""Size caps on `real-data` downloads and archive members."""

import io
import zipfile
from pathlib import Path

import pytest
from guitarvis_eval.download import md5_of
from guitarvis_eval.real import data
from real_fixtures import make_committed, write_zip
from test_real_data import MEMBER_A, archive_rows, open_row, run


def _archive_case(tmp_path: Path) -> Path:
    zipped = tmp_path / "remote" / "z.zip"
    write_zip(zipped, {MEMBER_A: b"x" * 5000})
    make_committed(tmp_path, archive_rows(zipped.as_uri(), md5_of(zipped), (MEMBER_A,)))
    return zipped


def _no_leftovers(tmp_path: Path) -> bool:
    source = tmp_path / "real" / "source"
    return not source.exists() or list(source.iterdir()) == []


def test_an_oversized_archive_download_is_stopped_by_the_byte_count(
    tmp_path, monkeypatch, capsys
):
    _archive_case(tmp_path)
    monkeypatch.setattr(data, "MAX_ARCHIVE_BYTES", 1000)

    class NoHeader:
        """A response that does not declare its length."""

        def __init__(self, inner):
            self.inner, self.headers = inner, {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.inner.close()

        def read(self, n=-1):
            return self.inner.read(n)

    real = data.urllib.request.urlopen
    monkeypatch.setattr(
        data.urllib.request, "urlopen", lambda *a, **k: NoHeader(real(*a, **k))
    )
    assert run(tmp_path) == 1
    err = capsys.readouterr().err
    assert "O1" in err and "1000-byte cap" in err
    assert _no_leftovers(tmp_path)


def test_content_length_over_the_cap_is_refused_before_the_body_is_read(
    tmp_path, monkeypatch, capsys
):
    _archive_case(tmp_path)
    monkeypatch.setattr(data, "MAX_ARCHIVE_BYTES", 1000)

    def unread(*args):
        raise AssertionError("the body was read")

    monkeypatch.setattr(data, "_copy_capped", unread)
    assert run(tmp_path) == 1
    err = capsys.readouterr().err
    assert "O1" in err and "1000-byte cap" in err
    assert _no_leftovers(tmp_path)


def test_a_plain_source_over_the_cap_is_refused(tmp_path, monkeypatch, capsys):
    src = tmp_path / "remote" / "a.wav"
    src.parent.mkdir()
    src.write_bytes(b"x" * 5000)
    make_committed(tmp_path, [open_row(src.as_uri(), md5_of(src))])
    monkeypatch.setattr(data, "MAX_SOURCE_BYTES", 1000)
    assert run(tmp_path) == 1
    err = capsys.readouterr().err
    assert "O1" in err and "1000-byte cap" in err
    assert _no_leftovers(tmp_path)


def test_a_member_over_the_cap_by_its_header_is_refused(tmp_path, monkeypatch):
    zipped = tmp_path / "z.zip"
    write_zip(zipped, {MEMBER_A: b"x" * 5000})
    monkeypatch.setattr(data, "MAX_MEMBER_BYTES", 1000)
    dest = tmp_path / "m.part"
    with pytest.raises(OSError, match="1000-byte cap"):
        data.extract_member(zipped, MEMBER_A, dest)
    assert not dest.exists()


def test_a_member_that_lies_about_its_size_is_stopped_while_streaming(
    tmp_path, monkeypatch
):
    zipped = tmp_path / "z.zip"
    write_zip(zipped, {MEMBER_A: b"x" * 5})  # the header says 5 bytes
    monkeypatch.setattr(data, "MAX_MEMBER_BYTES", 1000)
    monkeypatch.setattr(
        zipfile.ZipFile, "open", lambda self, info, *a, **k: io.BytesIO(b"x" * 50000)
    )
    dest = tmp_path / "m.part"
    with pytest.raises(OSError, match="1000-byte cap"):
        data.extract_member(zipped, MEMBER_A, dest)
    assert not dest.exists()
