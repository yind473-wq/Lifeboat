"""Shared cross-engine ZIP regression fixtures."""

import hashlib
import json
import struct
import zipfile
import zlib


def extra_decoded_bytes(path):
    """The claimed file is a proper prefix of the actual DEFLATE stream."""
    first = b"declared"
    row = {"path": "a", "bytes": len(first), "sha256": hashlib.sha256(first).hexdigest()}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "lifeboat.json",
            json.dumps({"schema": "lifeboat.bundle.v1", "files": [row], "omitted": []}),
        )
        archive.writestr("project/a", first + b"-not-in-declared-file")
    raw = bytearray(path.read_bytes())
    for header, position in [(b"PK\x03\x04", 14), (b"PK\x01\x02", 16)]:
        offset = raw.rindex(header) + position
        struct.pack_into("<I", raw, offset, zlib.crc32(first))
        struct.pack_into("<I", raw, offset + 8, len(first))
    path.write_bytes(raw)
