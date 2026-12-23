"""Read bounded v1 bundles without unpacking their contents.

All paths here are logical names. Only materialize to a new private scratch
directory on explicit request. A consumer writing a new archive checks the
payload again as it copies it, even after the initial verification pass.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import struct
import unicodedata
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, BinaryIO

MAX_ARCHIVE = 160 * 1024**2
MAX_CONTENT = 150 * 1024**2
MAX_META = 8 * 1024**2
MAX_FILES = 5000
MAX_DEPTH = 128
CHUNK = 256 * 1024

# ZIP and JSON decoders use several exception types for truncated input.
INVALID = (
    ValueError,
    OSError,
    RuntimeError,
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
    EOFError,
    zlib.error,
    struct.error,
    OverflowError,
)


def require(ok, message: str) -> None:
    if not ok:
        raise ValueError(message)


def unique_json(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate JSON key")
        obj[key] = value
    return obj


def reject_constant(_):
    raise ValueError("non-JSON constant")


def parse_json(data: bytes):
    return json.loads(
        data.decode("utf-8"), object_pairs_hook=unique_json, parse_constant=reject_constant
    )


def safe_path(path: object) -> str:
    if not isinstance(path, str):
        raise ValueError("invalid path")
    require(
        path and len(path.encode()) <= 4096 and not path.startswith("\ufeff"),
        "invalid path",
    )
    require(not re.search(r"[\\:\x00-\x1f]", path), "unsafe path")
    parts = path.split("/")
    require(
        len(parts) <= MAX_DEPTH and all(p not in ("", ".", "..") for p in parts),
        "unsafe or excessively deep path",
    )
    return path


def check_paths(paths: Iterable[str]) -> None:
    """Detect file/directory and portable prefix collisions in linear space."""
    tree = {}
    for path in paths:
        parts = safe_path(path).split("/")
        directory = tree
        for i, part in enumerate(parts):
            key = unicodedata.normalize("NFC", part).upper().lower()
            last = i == len(parts) - 1
            if key in directory:
                original, children = directory[key]
                require(original == part, "case or Unicode path collision")
                require(children is not None and not last, "duplicate or file/directory conflict")
            else:
                children = None if last else {}
                directory[key] = part, children
            if children is None:
                break
            directory = children


@contextmanager
def regular_file(path: Path, limit: int) -> Iterator[BinaryIO]:
    """Open one bounded regular file. Do not block on a named pipe."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    require(stat.S_ISREG(path.lstat().st_mode), "expected a regular file")
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode), "expected a regular file")
        require(info.st_size <= limit, "file exceeds size limit")
        yield stream


def read_small(path: Path, limit: int) -> bytes:
    with regular_file(path, limit) as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "file exceeds size limit")
    return data


@dataclass(frozen=True, slots=True)
class Member:
    path: str
    size: int
    digest: str

    @classmethod
    def parse(cls, row: dict) -> Member:
        require(isinstance(row, dict), "invalid manifest row")
        path = safe_path(row.get("path"))
        size, digest = row.get("bytes"), row.get("sha256")
        if type(size) is not int or not 0 <= size <= MAX_CONTENT:
            raise ValueError("invalid file size")
        if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("invalid file digest")
        return cls(path, size, digest)

    @property
    def key(self) -> tuple[int, str]:
        return self.size, self.digest

    def as_dict(self) -> dict:
        return {"path": self.path, "bytes": self.size, "sha256": self.digest}


def validate_members(rows: object) -> tuple[Member, ...]:
    if not isinstance(rows, list) or len(rows) > MAX_FILES:
        raise ValueError("invalid file list")
    files = tuple(Member.parse(row) for row in rows)
    require(sum(f.size for f in files) <= MAX_CONTENT, "content too large")
    check_paths("project/" + f.path for f in files)
    return files


def _check_directory(stream: IO[bytes]) -> tuple[int, int]:
    """Cap central directory allocation before zipfile creates ZIP records.

    v1 accepts only conventional single-volume ZIP. The trailer may carry
    a comment. A ZIP64 directory is outside the interchange profile.
    """
    end = stream.seek(0, os.SEEK_END)
    stream.seek(max(0, end - 65557))
    tail = stream.read(65557)
    pos = tail.rfind(b"PK\x05\x06")
    require(pos >= 0 and pos + 22 <= len(tail), "invalid ZIP trailer")
    disk, start_disk, on_disk, count, size, offset, comment = struct.unpack_from(
        "<4H2IH", tail, pos + 4
    )
    require(
        pos + 22 + comment == len(tail)
        and disk == start_disk == 0
        and count == on_disk
        and count <= MAX_FILES + 1,
        "invalid ZIP entry count",
    )
    require(
        size <= MAX_META and offset + size == end - len(tail) + pos,
        "invalid or oversized ZIP directory",
    )
    end_offset = end - len(tail) + pos
    if end_offset >= 20:
        stream.seek(end_offset - 20)
        require(stream.read(4) != b"PK\x06\x07", "unsupported ZIP64 locator")
    # Do not trust the count in the trailer alone. zipfile enumerates by size.
    stream.seek(offset)
    remaining = size
    for _ in range(count):
        header = stream.read(46)
        require(len(header) == 46 and header[:4] == b"PK\x01\x02", "bad central entry")
        require(struct.unpack_from("<H", header, 34)[0] == 0, "unsupported multi-volume entry")
        require(
            0xFFFFFFFF not in struct.unpack_from("<2I", header, 20)
            and struct.unpack_from("<I", header, 42)[0] != 0xFFFFFFFF,
            "unsupported ZIP64 entry",
        )
        skip = sum(struct.unpack_from("<3H", header, 28))
        remaining -= 46 + skip
        require(remaining >= 0, "central directory overrun")
        stream.seek(skip, os.SEEK_CUR)
    require(remaining == 0, "unexpected central entries")
    stream.seek(0)
    return count, offset


def check_extra(data: bytes) -> None:
    """Small writers can emit a ZIP64 extension without 32-bit sentinel lengths."""
    offset = 0
    while offset < len(data):
        require(offset + 4 <= len(data), "truncated extra field")
        field, size = struct.unpack_from("<HH", data, offset)
        offset += 4 + size
        require(field != 1 and offset <= len(data), "invalid or ZIP64 extra field")


def _directory(archive, count, *, allow_directories):
    """Validate entry types, encoding, flags and names before inspecting payloads."""
    infos = archive.infolist()
    require(len(infos) == count, "invalid ZIP entry count")
    names = {}
    directories = set()
    for info in infos:
        check_extra(info.extra)
        name = info.orig_filename
        require(info.filename == name, "ambiguous name")
        path = safe_path(name[:-1] if info.is_dir() else name)
        require(path not in names and path not in directories, "duplicate entry")
        require(name.isascii() or info.flag_bits & 0x800, "non-UTF-8 ZIP name")
        mode = stat.S_IFMT(info.external_attr >> 16)
        require(
            not info.flag_bits & ~0x80E and info.compress_type in (0, 8), "unsupported ZIP entry"
        )
        if info.compress_type == zipfile.ZIP_STORED:
            require(info.compress_size == info.file_size, "invalid stored file length")
        if info.is_dir():
            require(
                allow_directories and mode in (0, stat.S_IFDIR) and info.file_size == 0,
                "invalid directory",
            )
            directories.add(path)
            continue
        require(mode in (0, stat.S_IFREG), "non-regular entry")
        names[name] = info
    return names


def local_ranges(stream, infos, directory_start):
    """Validate even members skipped by a salvage plan before reading any data."""
    offsets = {}
    end = 0
    for item in sorted(infos, key=lambda info: info.header_offset):
        require(end <= item.header_offset <= directory_start - 30, "overlapping ZIP ranges")
        stream.seek(item.header_offset)
        header = stream.read(30)
        require(len(header) == 30 and header[:4] == b"PK\x03\x04", "bad local file header")
        flags, method = struct.unpack_from("<HH", header, 6)
        crc, compressed, size, length, extra = struct.unpack_from("<IIIHH", header, 14)
        require(
            flags == item.flag_bits and method == item.compress_type, "inconsistent ZIP headers"
        )
        require(compressed != 0xFFFFFFFF and size != 0xFFFFFFFF, "ZIP64 local header")
        if not flags & 8:
            require(
                (crc, compressed, size) == (item.CRC, item.compress_size, item.file_size),
                "inconsistent ZIP lengths or CRC",
            )
        require(stream.read(length) == item.orig_filename.encode(), "inconsistent local path")
        check_extra(stream.read(extra))
        offset = item.header_offset + 30 + length + extra
        end = offset + item.compress_size
        require(end <= directory_start, "out of bounds ZIP payload")
        if flags & 8:
            stream.seek(end)
            descriptor = stream.read(16)
            expected = struct.pack("<III", item.CRC, item.compress_size, item.file_size)
            if descriptor.startswith(expected):
                end += 12
            else:
                require(descriptor == b"PK\x07\x08" + expected, "invalid ZIP data descriptor")
                end += 16
            require(end <= directory_start, "ZIP data descriptor overrun")
        offsets[item.filename] = offset
    return offsets


@dataclass
class PayloadReader:
    """Validated, seekable member ranges. One reader per archive, used sequentially."""

    stream: IO[bytes]
    offsets: dict[str, int]
    names: dict[str, zipfile.ZipInfo]

    def blocks(self, name):
        # ZipExtFile truncates output to the declared size. Check the complete
        # raw DEFLATE stream with bounded input and output before trusting a hash.
        member = self.names[name]
        self.stream.seek(self.offsets[name])
        left = member.compress_size
        decoder = zlib.decompressobj(-15) if member.compress_type == 8 else None
        while left:
            data = self.stream.read(min(CHUNK, left))
            require(data, "truncated member")
            left -= len(data)
            if decoder is None:
                yield data
                continue
            while data:
                block = decoder.decompress(data, CHUNK)
                require(not decoder.unused_data, "trailing compressed data")
                if block:
                    yield block
                data = decoder.unconsumed_tail
        if decoder is not None:
            # Returned data can end at exactly a chunk boundary.
            while block := decoder.decompress(b"", CHUNK):
                yield block
            require(decoder.eof and not decoder.unused_data, "incomplete DEFLATE stream")


@dataclass
class ReadBudget:
    compressed: int
    expanded: int

    def consume(self, size):
        self.expanded -= size
        require(self.expanded >= 0, "source payload budget exceeded")


@contextmanager
def checked_directory(path, budget: ReadBudget | None, *, allow_directories=False):
    """Validate the ZIP envelope. This alone does not verify any file contents."""
    with regular_file(Path(path), MAX_ARCHIVE) as stream:
        if budget is not None:
            budget.compressed -= os.fstat(stream.fileno()).st_size
            require(budget.compressed >= 0, "source archive budget exceeded")
        count, directory_start = _check_directory(stream)
        with zipfile.ZipFile(stream) as archive:
            names = _directory(archive, count, allow_directories=allow_directories)
            offsets = local_ranges(stream, archive.infolist(), directory_start)
        yield PayloadReader(stream, offsets, names), names


def _info(archive, names) -> tuple[tuple[Member, ...], list, bool, str]:
    require("lifeboat.json" in names, "manifest missing")
    require(names["lifeboat.json"].file_size <= MAX_META, "manifest too large")
    meta = io.BytesIO()
    digest = hash_entry(archive, "lifeboat.json", names["lifeboat.json"].file_size, meta)
    manifest = parse_json(meta.getvalue())
    require(
        isinstance(manifest, dict) and manifest.get("schema") == "lifeboat.bundle.v1",
        "unsupported manifest",
    )
    require("name" not in manifest or isinstance(manifest["name"], str), "invalid name")
    omitted = manifest.get("omitted")
    if not isinstance(omitted, list):
        raise ValueError("invalid omissions")
    files = validate_members(manifest.get("files"))
    require(len(names) == len(files) + 1, "undeclared or missing payload")
    for f in files:
        info = names.get("project/" + f.path)
        require(info is not None and info.file_size == f.size, "missing or wrong-sized payload")
    return files, omitted, manifest.get("sensitiveFilesIncluded") is not False, digest


def hash_entry(archive: PayloadReader, name: str, length: int, sink=None) -> str:
    digest = hashlib.sha256()
    size = crc = 0
    for block in archive.blocks(name):
        size += len(block)
        require(size <= length, "file size exceeded")
        digest.update(block)
        crc = zlib.crc32(block, crc)
        if sink is not None:
            sink.write(block)
    require(size == length, "file size mismatch")
    require(crc == archive.names[name].CRC, "CRC mismatch")
    return digest.hexdigest()


@dataclass
class FileSource:
    """Open handle scoped to an ExitStack. Never trust a previous read on copy."""

    archive: PayloadReader
    prefix: str

    def copy(self, member: Member, sink: IO[bytes] | None = None) -> None:
        digest = hash_entry(self.archive, self.prefix + member.path, member.size, sink)
        require(digest == member.digest, "SHA-256 or size mismatch")


@dataclass
class Bundle(FileSource):
    """Valid only within the checked_bundle context."""

    files: tuple[Member, ...]
    omitted: list
    private: bool
    manifest_digest: str


@contextmanager
def checked_bundle(
    path: Path, *, stage: Path | None = None, budget: ReadBudget | None = None
) -> Iterator[Bundle]:
    """Verify all bytes before yielding. Optional staging is *only* for private temp dirs."""
    with checked_directory(path, budget) as (archive, names):
        bundle = Bundle(archive, "project/", *_info(archive, names))
        if budget is not None:
            budget.consume(sum(member.size for member in bundle.files))
        for member in bundle.files:
            if stage is None:
                bundle.copy(member)
            else:
                target = stage / member.path
                target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                with target.open("xb") as sink:
                    bundle.copy(member, sink)
                target.chmod(0o644)
        yield bundle
