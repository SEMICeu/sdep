"""The zip check refuses every zip that ClamAV cannot check completely."""

import bz2
import gzip
import io
import lzma
import struct
import tarfile
import zipfile
import zlib
from pathlib import Path

import pytest
from app.security import zip_check
from app.security.zip_check import MAX_UNPACKED_SIZE, PART_SIZE, find_zip_problem

from tests.api.zip_stub import ZIP, encrypted_zip

SHAPEFILES = Path(__file__).resolve().parents[3] / "test-data" / "shapefiles"

CENTRAL_MAGIC = b"PK\x01\x02"
END_MAGIC = b"PK\x05\x06"
DAMAGED = "incomplete or damaged"


def _zip(
    content: bytes = b"content",
    name: str = "area.shp",
    method: int = zipfile.ZIP_DEFLATED,
    zip64: bool = False,
) -> bytes:
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(buffer, "w", method) as archive,
        archive.open(name, "w", force_zip64=zip64) as target,
    ):
        target.write(content)
    return buffer.getvalue()


def _changed(data: bytes, position: int, value: bytes) -> bytes:
    return data[:position] + value + data[position + len(value) :]


def _streamed_zip() -> bytes:
    """Written to a stream that cannot go back, so the size is only in the file list."""

    class Stream(io.BytesIO):
        def tell(self) -> int:
            raise OSError

    stream = Stream()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("area.shp", b"content")
    return stream.getvalue()


def _listed_twice_zip() -> bytes:
    data = _zip()
    start = data.index(CENTRAL_MAGIC)
    entries = data[start : data.rindex(END_MAGIC)] * 2
    end = struct.pack("<4s4H2IH", END_MAGIC, 0, 0, 2, 2, len(entries), start, 0)
    return data[:start] + entries + end


def _zip_with_extra_field(field: int) -> bytes:
    info = zipfile.ZipInfo("area.shp")
    info.extra = struct.pack("<2H4s", field, 4, b"data")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(info, b"content")
    return buffer.getvalue()


def _packed_by_hand(packed: bytes, method: int) -> bytes:
    """A zip around content that is already packed, e.g. content that stops halfway."""
    data = bytearray(_zip(content=packed, method=zipfile.ZIP_STORED))
    data[8] = method  # Header in front of the file
    data[data.rindex(CENTRAL_MAGIC) + 10] = method  # File list
    return bytes(data)


def _tar(content: bytes) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        info = tarfile.TarInfo("area.shp")
        info.size = len(content)
        archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


# ClamAV cannot read LZMA, so it calls a zip with this inner zip clean
LZMA_ZIP = _zip(method=zipfile.ZIP_LZMA)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(ZIP, id="stored"),
        pytest.param(_zip(), id="deflate"),
        pytest.param(_zip(method=zipfile.ZIP_BZIP2), id="bzip2"),
        pytest.param(_zip(content=b""), id="empty file"),
        pytest.param(_streamed_zip(), id="streamed"),
        pytest.param(_zip_with_extra_field(0x5455), id="other extra field"),
        pytest.param(_zip(content=b"BZh is plain text"), id="text like bzip2"),
        pytest.param(_zip(content=b"PK\x05\x06 only"), id="one zip signature"),
    ],
)
def test_plain_zip_is_accepted(data: bytes):
    assert find_zip_problem(data) is None


@pytest.mark.parametrize(
    "path", sorted(SHAPEFILES.glob("*.zip")), ids=lambda path: path.stem
)
def test_real_shapefile_is_accepted(path: Path):
    assert find_zip_problem(path.read_bytes()) is None


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        pytest.param(encrypted_zip(), "encrypted", id="encrypted"),
        pytest.param(_zip(zip64=True), "zip64", id="zip64"),
        pytest.param(_zip(method=zipfile.ZIP_LZMA), "compression", id="lzma"),
        pytest.param(_listed_twice_zip(), "more than once", id="listed twice"),
        pytest.param(_zip(content=_zip()), "zip inside", id="zip in zip"),
        pytest.param(
            _zip(content=_zip(), method=zipfile.ZIP_STORED),
            "zip inside",
            id="zip in zip, stored",
        ),
        pytest.param(
            _zip(content=b"prefix" + _zip(), name="inner.ZIP"),
            "zip inside",
            id="zip in zip, by name",
        ),
        # The header in front of the file: method at 8, compressed size at 18
        pytest.param(_changed(_zip(), 8, b"\x0e"), DAMAGED, id="other method"),
        pytest.param(_changed(_zip(), 18, b"\0\0"), DAMAGED, id="other size"),
        pytest.param(_changed(_zip(), 0, b"XX"), DAMAGED, id="no file header"),
        # The content starts after the header (30) and the name (8)
        pytest.param(_changed(_zip(), 38, b"\xff\xff"), DAMAGED, id="bad content"),
        pytest.param(b"no zip", DAMAGED, id="no zip"),
    ],
)
def test_zip_that_clamav_cannot_check_is_refused(data: bytes, problem: str):
    assert problem in (find_zip_problem(data) or "")


@pytest.mark.parametrize(
    "method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2]
)
@pytest.mark.parametrize(
    "content",
    [
        pytest.param(LZMA_ZIP, id="other name"),
        pytest.param(b"prefix" + LZMA_ZIP, id="bytes in front"),
        pytest.param(b"prefix" + LZMA_ZIP + b"x" * 100_000, id="bytes around"),
        pytest.param(b"x" * (PART_SIZE + 5) + LZMA_ZIP, id="in the second part"),
    ],
)
def test_hidden_zip_is_refused(content: bytes, method: int):
    data = _zip(content=content, name="area.bin", method=method)
    assert "zip inside" in (find_zip_problem(data) or "")


def test_hidden_zip_is_found_when_a_signature_is_split_over_two_parts():
    for position in range(1, 4):
        front = b"x" * (PART_SIZE - LZMA_ZIP.index(END_MAGIC) - position)
        data = _zip(content=front + LZMA_ZIP)
        assert "zip inside" in (find_zip_problem(data) or "")


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"7z\xbc\xaf\x27\x1c", id="7z"),
        pytest.param(b"Rar!\x1a\x07\x01\x00", id="rar"),
        pytest.param(gzip.compress(LZMA_ZIP), id="gzip"),
        pytest.param(bz2.compress(LZMA_ZIP), id="bzip2"),
        pytest.param(lzma.compress(LZMA_ZIP), id="xz"),
        pytest.param(_tar(b"content"), id="tar"),
    ],
)
def test_other_archive_in_the_zip_is_refused(content: bytes):
    assert "an archive inside" in (find_zip_problem(_zip(content=content)) or "")


@pytest.mark.parametrize("method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2])
def test_unpacked_size_is_limited(method: int):
    largest = _zip(content=bytes(MAX_UNPACKED_SIZE), method=method)
    too_large = _zip(content=bytes(MAX_UNPACKED_SIZE + 1), method=method)
    assert find_zip_problem(largest) is None
    assert "100 MiB" in (find_zip_problem(too_large) or "")


def test_unpacked_size_counts_all_files_together(monkeypatch):
    monkeypatch.setattr(zip_check, "MAX_UNPACKED_SIZE", 10)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("area.shp", b"123456")
        archive.writestr("area.dbf", b"123456")
    assert "after unpacking" in (find_zip_problem(buffer.getvalue()) or "")


@pytest.mark.parametrize(
    ("packed", "method"),
    [
        pytest.param(
            zlib.compress(b"content" * 99, wbits=-15)[:-4],
            zipfile.ZIP_DEFLATED,
            id="deflate",
        ),
        pytest.param(bz2.compress(b"content" * 99)[:-4], zipfile.ZIP_BZIP2, id="bzip2"),
    ],
)
def test_content_that_stops_halfway_is_refused(packed: bytes, method: int):
    assert DAMAGED in (find_zip_problem(_packed_by_hand(packed, method)) or "")


def test_entry_without_content_is_accepted():
    data = _packed_by_hand(b"", zipfile.ZIP_DEFLATED)
    assert find_zip_problem(data) is None
