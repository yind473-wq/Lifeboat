"""Counterexamples for the project's strict single-volume ZIP interchange profile."""

import hashlib
import io
import json
import random
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_archive import write_bundle
from zip_fixtures import extra_decoded_bytes

from tools import inventory_bundle, rescue, salvage, verify_bundle
from tools.archive import CHUNK


class NonSeekable(io.BytesIO):
    def seek(self, *_):
        raise io.UnsupportedOperation("stream fixture")


class StreamTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.reference = root / "inventory"
        self.source = write_bundle(root / "source", {"a": b"declared"})
        self.pin = inventory_bundle(self.source, output=self.reference)["inventory_id"]
        self.bad = root / "bad.lifeboat"

    def test_invisible_trailer_and_corrupt_stream_boundaries(self):
        extra_decoded_bytes(self.bad)
        self.assertEqual(verify_bundle(self.bad)["integrity"]["status"], "failed")
        self.assertEqual(rescue(self.reference, [self.bad])["status"], "blocked")
        for adjustment in (-1, 1):
            # Preserve the directory. Shorten or extend the recorded deflate member.
            write_bundle(
                self.bad, {"a": b"declared", "b": b"other"}, compression=zipfile.ZIP_DEFLATED
            )
            raw = bytearray(self.bad.read_bytes())
            for signature, pos in [(b"PK\x03\x04", 18), (b"PK\x01\x02", 20)]:
                start = raw.index(signature, raw.index(signature) + 1) + pos
                value = struct.unpack_from("<I", raw, start)[0]
                struct.pack_into("<I", raw, start, value + adjustment)
            self.bad.write_bytes(raw)
            self.assertEqual(verify_bundle(self.bad)["integrity"]["status"], "failed")
        extra_decoded_bytes(self.bad)
        result = salvage(self.reference, [self.bad], expect=self.pin)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["entries"]["unreadable"], 1)

    def test_skipped_members_also_need_valid_local_headers(self):
        write_bundle(self.bad, {"ok": b"declared", "unneeded": b"unrelated"})
        initial = self.bad.read_bytes()
        for offset in [0, 6, 8, 14, 18, 22, 30]:
            raw = bytearray(initial)
            raw[raw.rindex(b"PK\x03\x04") + offset] ^= 1
            self.bad.write_bytes(raw)
            self.assertEqual(
                salvage(self.reference, [self.source, self.bad], expect=self.pin)["status"],
                "blocked",
            )

    def test_multiple_deflate_blocks_and_data_descriptors(self):
        rng = random.Random(687)
        for size in [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK, 3 * CHUNK + 1]:
            for data in [b"x" * size, rng.randbytes(size)]:
                buffer = NonSeekable()
                with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("project/a", data)
                    row = {"path": "a", "bytes": size, "sha256": hashlib.sha256(data).hexdigest()}
                    archive.writestr(
                        "lifeboat.json",
                        json.dumps({"schema": "lifeboat.bundle.v1", "files": [row], "omitted": []}),
                    )
                self.bad.write_bytes(buffer.getvalue())
                self.assertEqual(verify_bundle(self.bad)["integrity"]["status"], "passed")

    def test_salvage_requires_unambiguous_data_descriptors(self):
        buffer = NonSeekable()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("a", b"declared")
        raw = bytearray(buffer.getvalue())
        marker = raw.index(b"PK\x07\x08")
        raw[marker + 4] ^= 1
        self.bad.write_bytes(raw)
        self.assertEqual(salvage(self.reference, [self.bad], expect=self.pin)["status"], "blocked")
        raw[marker + 4] ^= 1
        del raw[marker : marker + 4]
        struct.pack_into("<I", raw, len(raw) - 6, raw.index(b"PK\x01\x02"))
        self.bad.write_bytes(raw)
        self.assertEqual(salvage(self.reference, [self.bad], expect=self.pin)["status"], "ready")

    def test_zip64_local_header_is_unsupported(self):
        with (
            zipfile.ZipFile(self.bad, "w") as archive,
            archive.open("a", "w", force_zip64=True) as dest,
        ):
            dest.write(b"declared")
        self.assertEqual(salvage(self.reference, [self.bad], expect=self.pin)["status"], "blocked")
