"""Minimal ZIP test data with valid magic bytes (PK\\x03\\x04)."""

import io
import zipfile

_buf = io.BytesIO()
with zipfile.ZipFile(_buf, "w") as zf:
    zf.writestr("stub.txt", "test")
ZIP = _buf.getvalue()


def zip_named(tag: str = "") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("stub.txt", tag or "test")
    return buf.getvalue()


def encrypted_zip() -> bytes:
    """A zip whose entry is marked as encrypted (general purpose bit 0).

    The standard library cannot write encrypted zips, so the flag is set by hand in
    the local header and in the table of contents. The content stays readable.
    """
    data = bytearray(ZIP)
    data[6] |= 0x1  # Local file header, general purpose bit flag
    central = data.index(b"PK\x01\x02")
    data[central + 8] |= 0x1  # Central directory entry, general purpose bit flag
    return bytes(data)
