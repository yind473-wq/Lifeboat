"""Portable, deterministic references to the *intended* contents of a recovery.

An inventory is saved independently of the backup. Its fingerprint must come
from a trusted channel. A hash from the inventory itself cannot provide trust.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .archive import (
    MAX_CONTENT,
    MAX_FILES,
    MAX_META,
    Bundle,
    Member,
    check_paths,
    parse_json,
    read_small,
    require,
    safe_path,
    validate_members,
)

SCHEMA = "lifeboat.inventory.v1"


def canonical(value) -> bytes:
    """Wire profile uses arrays, UTF-8 scalar strings and small integers only."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def fingerprint(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _sorted(rows):
    # Unicode scalar order is also UTF-8 byte order (not JS default UTF-16).
    return tuple(sorted(rows, key=lambda row: row.path))


@dataclass(frozen=True, slots=True)
class Omission:
    path: str
    size: int
    reason: str

    @classmethod
    def parse(cls, row: dict) -> Omission:
        require(
            isinstance(row, dict) and set(row) == {"path", "bytes", "reason"},
            "invalid omission entry",
        )
        path = safe_path(row["path"])
        size, reason = row["bytes"], row["reason"]
        require(type(size) is int and 0 <= size <= 2**53 - 1, "invalid omission size")
        require(
            isinstance(reason, str) and re.fullmatch(r"[a-z0-9-]{1,64}", reason),
            "invalid omission code",
        )
        return cls(path, size, reason)

    def as_dict(self) -> dict:
        return {"path": self.path, "bytes": self.size, "reason": self.reason}


@dataclass(frozen=True, slots=True)
class Inventory:
    files: tuple[Member, ...]
    omitted: tuple[Omission, ...]
    private: bool

    @classmethod
    def create(cls, files, omitted=(), private=False) -> Inventory:
        files, omitted = _sorted(files), _sorted(omitted)
        require(type(private) is bool, "invalid sensitive flag")
        require(
            0 < len(files) <= MAX_FILES and len(omitted) <= MAX_FILES, "invalid inventory count"
        )
        require(sum(f.size for f in files) <= MAX_CONTENT, "inventory too large")
        check_paths("project/" + f.path for f in files)
        check_paths(f.path for f in (*files, *omitted))
        result = cls(files, omitted, private)
        require(len(result.as_bytes()) <= MAX_META, "inventory metadata too large")
        return result

    @classmethod
    def from_bundle(cls, bundle: Bundle) -> Inventory:
        require(len(bundle.omitted) <= MAX_FILES, "too many omissions")
        return cls.create(
            bundle.files, (Omission.parse(row) for row in bundle.omitted), bundle.private
        )

    @classmethod
    def read(cls, path: Path) -> Inventory:
        data = parse_json(read_small(path, MAX_META))
        require(
            isinstance(data, dict)
            and set(data) == {"schema", "files", "omitted", "sensitiveFilesIncluded"}
            and data["schema"] == SCHEMA,
            "unexpected inventory schema",
        )
        files = validate_members(data["files"])
        require(
            all(set(row) == {"path", "bytes", "sha256"} for row in data["files"]),
            "unexpected inventory file fields",
        )
        require(
            isinstance(data["omitted"], list) and len(data["omitted"]) <= MAX_FILES,
            "invalid omissions",
        )
        return cls.create(
            files, (Omission.parse(row) for row in data["omitted"]), data["sensitiveFilesIncluded"]
        )

    def manifest(self) -> dict:
        return {
            "schema": "lifeboat.bundle.v1",
            "name": "Recovered project",
            "sensitiveFilesIncluded": self.private,
            "files": [f.as_dict() for f in self.files],
            "omitted": [row.as_dict() for row in self.omitted],
        }

    def as_bytes(self) -> bytes:
        data = self.manifest()
        del data["name"]
        data["schema"] = SCHEMA
        return canonical(data) + b"\n"

    def rows(self) -> list:
        return [[f.path, f.size, f.digest] for f in self.files]

    @property
    def files_id(self) -> str:
        return fingerprint(["lifeboat.files.v1", self.rows()])

    @property
    def pin(self) -> str:
        excluded = [[f.path, f.size, f.reason] for f in self.omitted]
        return fingerprint([SCHEMA, self.private, self.rows(), excluded])

    def summary(self) -> dict:
        return {
            "inventory_id": self.pin,
            "files_id": self.files_id,
            "files": len(self.files),
            "bytes": sum(f.size for f in self.files),
            "omitted": len(self.omitted),
            "sensitive_files_included": self.private,
        }
