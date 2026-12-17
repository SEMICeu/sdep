"""Refuse a zip that ClamAV cannot check completely, before the malware scan.

ClamAV skips a file that it cannot read, without an alert, and calls the zip clean.
So SDEP only accepts a plain zip. For the reasons, see docs/SECURITY.md "Zip check".
"""

import bz2
import io
import struct
import zipfile
import zlib
from collections.abc import Iterator

ZIP_MAGIC = b"PK\x03\x04"
# Every zip has a file list, and an end record after it
FILE_LIST_MAGIC = b"PK\x01\x02"
END_MAGIC = b"PK\x05\x06"

# The first bytes of other archive types, that could hide a zip one level deeper
ARCHIVE_MAGICS = (
    b"7z\xbc\xaf\x27\x1c",  # 7z
    b"Rar!\x1a\x07",  # RAR
    b"\x1f\x8b\x08",  # gzip
    b"\xfd7zXZ\x00",  # xz
    *(b"BZh%d1AY&SY" % level for level in range(1, 10)),  # bzip2
)
TAR_MAGIC = b"ustar"
TAR_MAGIC_POSITION = 257

# A zip bomb unpacks to a huge size, so stop at a size that no area needs
MAX_UNPACKED_SIZE = 100 * 1024 * 1024
PART_SIZE = 1024 * 1024

# Compression methods that ClamAV can read
SCANNABLE_METHODS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2}

ENCRYPTED_FLAGS = 0x1 | 0x2000  # Bit 0: encrypted content, bit 13: hidden header
SIZE_FOLLOWS_FLAG = 0x8  # Bit 3: the size is only in the file list
ZIP64_FIELD = 0x0001

# The header in front of each file: magic bytes, version, flags, method, time, date,
# checksum, compressed size, size, length of the name, length of the extra fields
FILE_HEADER = struct.Struct("<4s5H3I2H")

ZIP_INSIDE = "a zip inside the zip is not accepted."


def find_zip_problem(filedata: bytes) -> str | None:
    """Return why the zip is refused, or None when ClamAV can check all of it."""
    try:
        with zipfile.ZipFile(io.BytesIO(filedata)) as archive:
            files = archive.infolist()
        # ClamAV skips a file that the file list names twice
        if len({file.header_offset for file in files}) < len(files):
            return "it lists the same file more than once."
        for file in files:
            if problem := _find_header_problem(filedata, file):
                return problem
        return _find_content_problem(filedata, files)
    except zipfile.BadZipFile, struct.error, zlib.error, OSError, EOFError:
        return "the archive structure is incomplete or damaged."


def _find_header_problem(filedata: bytes, file: zipfile.ZipInfo) -> str | None:
    magic, _, flags, method, _, _, _, size, _, name_length, extra_length = (
        FILE_HEADER.unpack_from(filedata, file.header_offset)
    )
    if magic != ZIP_MAGIC:
        raise zipfile.BadZipFile

    if (flags | file.flag_bits) & ENCRYPTED_FLAGS:
        return "encrypted archives are not accepted."

    extra_start = file.header_offset + FILE_HEADER.size + name_length
    extra = filedata[extra_start : extra_start + extra_length]
    if _has_zip64_field(extra) or _has_zip64_field(file.extra):
        return "the zip64 format is not accepted."

    if file.compress_type not in SCANNABLE_METHODS:
        return "only the compression methods Deflate, BZip2 and none are accepted."

    # ClamAV reads the header in front of the file, a zip program reads the file list.
    # When they differ, ClamAV scans something else than the user unpacks.
    same_size = flags & SIZE_FOLLOWS_FLAG or size == file.compress_size
    if method != file.compress_type or not same_size:
        raise zipfile.BadZipFile

    # A zip in the zip could hide all of the above one level deeper
    if file.filename.lower().endswith(".zip"):
        return ZIP_INSIDE
    return None


def _find_content_problem(filedata: bytes, files: list[zipfile.ZipInfo]) -> str | None:
    """Unpack every file, to find an archive under another name."""
    unpacked_size = 0
    for file in files:
        start = b""
        end_of_previous = b""
        has_file_list = False
        for part in _unpack(_packed_content(filedata, file), file.compress_type):
            unpacked_size += len(part)
            if unpacked_size > MAX_UNPACKED_SIZE:
                return "it is larger than 100 MiB after unpacking."

            if len(start) < TAR_MAGIC_POSITION + len(TAR_MAGIC):
                start += part
                if start.startswith(ZIP_MAGIC):
                    return ZIP_INSIDE
                if _is_other_archive(start):
                    return "an archive inside the zip is not accepted."

            # Search everything: a zip with extra bytes around it still opens.
            # A signature can be split over two parts, so keep the last 3 bytes.
            searched = end_of_previous + part
            has_file_list = has_file_list or FILE_LIST_MAGIC in searched
            if has_file_list and END_MAGIC in searched:
                return ZIP_INSIDE
            end_of_previous = searched[-3:]
    return None


def _is_other_archive(start: bytes) -> bool:
    return start.startswith(ARCHIVE_MAGICS) or start.startswith(
        TAR_MAGIC, TAR_MAGIC_POSITION
    )


def _packed_content(filedata: bytes, file: zipfile.ZipInfo) -> bytes:
    *_, name_length, extra_length = FILE_HEADER.unpack_from(
        filedata, file.header_offset
    )
    start = file.header_offset + FILE_HEADER.size + name_length + extra_length
    return filedata[start : start + file.compress_size]


def _has_zip64_field(extra: bytes) -> bool:
    """Walk through the extra fields: each has an ID, a length and data."""
    position = 0
    while position + 4 <= len(extra):
        field, length = struct.unpack_from("<2H", extra, position)
        if field == ZIP64_FIELD:
            return True
        position += 4 + length
    return False


def _unpack(content: bytes, method: int) -> Iterator[bytes]:
    """Unpack in parts of at most 1 MiB, so a zip bomb never fills the memory."""
    if method == zipfile.ZIP_STORED:
        yield content
        return
    if not content:
        return

    if method == zipfile.ZIP_DEFLATED:
        deflate = zlib.decompressobj(-zlib.MAX_WBITS)
        while not deflate.eof:
            part = deflate.decompress(content, PART_SIZE)
            content = deflate.unconsumed_tail
            if not part and not deflate.eof:
                raise zipfile.BadZipFile  # The content stops halfway
            yield part
        return

    bzip2 = bz2.BZ2Decompressor()
    while not bzip2.eof:
        part = bzip2.decompress(content, PART_SIZE)
        content = b""  # The decompressor keeps what it did not unpack yet
        if not part and not bzip2.eof:
            raise zipfile.BadZipFile
        yield part
