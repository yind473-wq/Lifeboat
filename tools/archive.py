"""Read bounded v1 bundles without unpacking their contents.

All paths here are logical names. Only materialize to a new private scratch
directory on explicit request. A consumer writing a new archive checks the
payload again as it copies it, even after the initial verification pass.
"""

from __future__ import annotations

import hashlib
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
from typing import BinaryIO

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


def safe_path(path: str) -> str:
    require(
        isinstance(path, str)
        and path
        and len(path.encode()) <= 4096
        and not path.startswith("\ufeff"),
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
        require(type(size) is int and 0 <= size <= MAX_CONTENT, "invalid file size")
        require(
            isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest), "invalid file digest"
        )
        return cls(path, size, digest)

    @property
    def key(self) -> tuple[int, str]:
        return self.size, self.digest

    def as_dict(self) -> dict:
        return {"path": self.path, "bytes": self.size, "sha256": self.digest}


def validate_members(rows: list) -> tuple[Member, ...]:
    require(isinstance(rows, list) and len(rows) <= MAX_FILES, "invalid file list")
    files = tuple(Member.parse(row) for row in rows)
    require(sum(f.size for f in files) <= MAX_CONTENT, "content too large")
    check_paths("project/" + f.path for f in files)
    return files


def _check_directory(stream: BinaryIO) -> int:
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
    # Do not trust the count in the trailer alone. zipfile enumerates by size.
    stream.seek(offset)
    remaining = size
    for _ in range(count):
        header = stream.read(46)
        require(len(header) == 46 and header[:4] == b"PK\x01\x02", "bad central entry")
        skip = sum(struct.unpack_from("<3H", header, 28))
        remaining -= 46 + skip
        require(remaining >= 0, "central directory overrun")
        stream.seek(skip, os.SEEK_CUR)
    require(remaining == 0, "unexpected central entries")
    stream.seek(0)
    return count


def _info(archive: zipfile.ZipFile, count: int) -> tuple[tuple[Member, ...], list, bool]:
    infos = archive.infolist()
    require(len(infos) == count, "invalid ZIP entry count")
    names = {}
    for info in infos:
        name = safe_path(info.orig_filename)
        require(name not in names and info.filename == name, "duplicate or ambiguous name")
        require(name.isascii() or info.flag_bits & 0x800, "non-UTF-8 ZIP name")
        mode = stat.S_IFMT(info.external_attr >> 16)
        require(not info.is_dir() and mode in (0, stat.S_IFREG), "non-regular entry")
        require(not info.flag_bits & 1 and info.compress_type in (0, 8), "unsupported ZIP entry")
        if info.compress_type == zipfile.ZIP_STORED:
            require(info.compress_size == info.file_size, "invalid stored file length")
        names[name] = info
    require("lifeboat.json" in names, "manifest missing")
    require(names["lifeboat.json"].file_size <= MAX_META, "manifest too large")
    manifest = parse_json(archive.read("lifeboat.json"))
    require(
        isinstance(manifest, dict) and manifest.get("schema") == "lifeboat.bundle.v1",
        "unsupported manifest",
    )
    require("name" not in manifest or isinstance(manifest["name"], str), "invalid name")
    omitted = manifest.get("omitted")
    require(isinstance(omitted, list), "invalid omissions")
    files = validate_members(manifest.get("files"))
    require(len(names) == len(files) + 1, "undeclared or missing payload")
    for f in files:
        info = names.get("project/" + f.path)
        require(info is not None and info.file_size == f.size, "missing or wrong-sized payload")
    return files, omitted, manifest.get("sensitiveFilesIncluded") is not False


@dataclass
class Bundle:
    """Valid only within the checked_bundle context."""

    archive: zipfile.ZipFile
    files: tuple[Member, ...]
    omitted: list
    private: bool

    def copy(self, member: Member, sink: BinaryIO | None = None) -> None:
        digest = hashlib.sha256()
        size = 0
        with self.archive.open("project/" + member.path) as source:
            while block := source.read(CHUNK):
                size += len(block)
                require(size <= member.size, "file size exceeded")
                digest.update(block)
                if sink is not None:
                    sink.write(block)
        require((size, digest.hexdigest()) == member.key, "SHA-256 or size mismatch")


@contextmanager
def checked_bundle(
    path: Path, *, stage: Path | None = None, budget: list[int] | None = None
) -> Iterator[Bundle]:
    """Verify all bytes before yielding. Optional staging is *only* for private temp dirs."""
    with regular_file(Path(path), MAX_ARCHIVE) as stream:
        if budget is not None:
            budget[0] -= os.fstat(stream.fileno()).st_size
            require(budget[0] >= 0, "source archive budget exceeded")
        count = _check_directory(stream)
        with zipfile.ZipFile(stream) as archive:
            bundle = Bundle(archive, *_info(archive, count))
            if budget is not None:
                budget[1] -= sum(member.size for member in bundle.files)
                require(budget[1] >= 0, "source payload budget exceeded")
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
