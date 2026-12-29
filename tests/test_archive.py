import hashlib
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import verify_bundle
from tools.archive import CHUNK, check_paths, checked_bundle, read_small


def write_bundle(path, files, *, omitted=None, private=False, compression=zipfile.ZIP_STORED):
    rows = [
        {"path": key, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for key, data in files.items()
    ]
    meta = {
        "schema": "lifeboat.bundle.v1",
        "files": rows,
        "omitted": omitted or [],
        "sensitiveFilesIncluded": private,
    }
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        archive.writestr("lifeboat.json", json.dumps(meta))
        for name, data in files.items():
            archive.writestr("project/" + name, data)
    return path


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "data.lifeboat"

    def test_read_only_does_not_stage_or_bulk_read_members(self):
        data = {"模型/项目.bin": b"z" * (3 * CHUNK + 10)}
        for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            write_bundle(self.path, data, compression=method)
            original = zipfile.ZipFile.read

            def meta_only(z, name, *args, original=original):
                self.assertEqual(name, "lifeboat.json")
                return original(z, name, *args)

            with (
                patch("tools.verify.tempfile.TemporaryDirectory", side_effect=AssertionError),
                patch.object(zipfile.ZipFile, "read", meta_only),
            ):
                self.assertEqual(verify_bundle(self.path)["integrity"]["status"], "passed")
            with checked_bundle(self.path) as bundle:
                self.assertEqual(bundle.files[0].size, 3 * CHUNK + 10)

    def test_portable_collisions_and_depth(self):
        for pair in [
            ("À/a", "A\u0300/b"),
            ("x", "x/y"),
            ("x/y", "x"),
            ("目录/ß", "目录/SS"),
            ("x/" * 128 + "y",),
        ]:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                check_paths(pair)
        check_paths(["a/b", "a/c", "a/d/first", "a/d/second"])

    def test_bad_zip_trailer_and_truncation(self):
        raw = write_bundle(self.path, {"x": b"test"}).read_bytes()
        for malformed in (raw[:-1], raw + b"x", b"bad", b"", raw[:-12] + b"\xff" * 12):
            self.path.write_bytes(malformed)
            self.assertEqual(verify_bundle(self.path)["integrity"]["status"], "failed")

    def test_unsupported_mode_and_compression(self):
        for mode, method in ((stat.S_IFLNK, zipfile.ZIP_STORED), (stat.S_IFREG, zipfile.ZIP_BZIP2)):
            with zipfile.ZipFile(self.path, "w") as z:
                info = zipfile.ZipInfo("lifeboat.json")
                info.external_attr = mode << 16
                z.writestr(info, b"{}", compress_type=method)
            self.assertEqual(verify_bundle(self.path)["integrity"]["status"], "failed")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX pipe")
    def test_special_input_is_not_read(self):
        os.mkfifo(self.path)
        self.assertEqual(verify_bundle(self.path)["integrity"]["status"], "failed")

    def test_limit_before_parsing(self):
        self.path.write_bytes(b"123456789")
        with self.assertRaises(ValueError):
            read_small(self.path, 8)
        with patch("tools.archive.MAX_ARCHIVE", 8):
            self.assertIn("size limit", verify_bundle(self.path)["integrity"]["reason"])
