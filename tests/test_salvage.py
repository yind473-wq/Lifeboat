import contextlib
import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_archive import write_bundle

from tools import inventory_bundle, rescue, salvage, verify_bundle
from tools.cli import main


class SalvageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inv = self.root / "inventory.json"
        self.target = {"lib/a": b"first-file", "lib/b": b"second-one", "empty": b""}
        self.source = write_bundle(self.root / "good.lifeboat", self.target)
        self.pin = inventory_bundle(self.source, output=self.inv)["inventory_id"]
        self.output = self.root / "restored.lifeboat"
        self.damaged = []
        for path in ("lib/a", "lib/b"):
            raw = bytearray(self.source.read_bytes())
            raw[raw.index(self.target[path])] ^= 1
            broken = self.root / (path[-1] + ".lifeboat")
            broken.write_bytes(raw)
            self.damaged.append(broken)

    def repair(self, *archives):
        return salvage(self.inv, archives, expect=self.pin, output=self.output)

    def test_individually_broken_backups_jointly_restore_exactly(self):
        self.source.unlink()
        for donor in self.damaged:
            self.assertEqual(verify_bundle(donor)["integrity"]["status"], "failed")
            r = self.repair(donor)
            self.assertEqual(r["status"], "incomplete")
            self.assertEqual(r["entries"]["unreadable"], 1)
            self.assertFalse(self.output.exists())
        self.assertEqual(rescue(self.inv, self.damaged, expect=self.pin)["status"], "blocked")
        report = self.repair(*self.damaged)
        self.assertEqual(report["status"], "recovered")
        self.assertEqual(report["entries"]["unreadable"], 2)
        self.assertEqual(report["minimum_sources_for_available"], 2)
        self.assertEqual(report["source_integrity"], "not-established")
        self.assertEqual(report["execution"], "not-run")
        self.assertNotIn("lib/", json.dumps(report))
        self.assertEqual(inventory_bundle(self.output)["inventory_id"], self.pin)
        with zipfile.ZipFile(self.output) as z:
            for path, data in self.target.items():
                self.assertEqual(z.read("project/" + path), data)

    def test_non_manifest_zip_and_renamed_content_do_not_import_extras(self):
        donor = self.root / "folder.zip"
        with zipfile.ZipFile(donor, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("folder/", b"")
            archive.writestr("folder/renamed", self.target["lib/a"])
            archive.writestr("wrong", b"x" * 10)
            archive.writestr("junk", b"never needed")
        result = self.repair(self.damaged[0], donor)
        self.assertEqual(result["status"], "recovered")
        self.assertEqual(result["counts"]["remapped"], 1)
        self.assertEqual(result["entries"]["wrong_content"], 1)
        self.assertEqual(result["entries"]["skipped_length"], 1)
        self.assertNotIn(b"never needed", self.output.read_bytes())

    def test_bad_metadata_is_not_used_as_a_reference(self):
        donor = self.root / "untrusted.lifeboat"
        with zipfile.ZipFile(donor, "w") as z:
            z.writestr("lifeboat.json", b"unreadable")
            for name, value in self.target.items():
                z.writestr("project/" + name, value)
        self.assertEqual(verify_bundle(donor)["integrity"]["status"], "failed")
        self.assertEqual(self.repair(donor)["status"], "recovered")
        self.assertTrue(inventory_bundle(self.output)["inventory_id"] == self.pin)

    def test_empty_catalog_and_wrong_pin(self):
        archive = self.root / "zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("lib/a", b"x" * 10)
        report = self.repair(archive)
        self.assertEqual(report["available_files"], 0)
        self.assertEqual(report["counts"]["different"], 1)
        for pin in (None, "", "0" * 64):
            with patch("tools.salvage_zip.checked_directory", side_effect=AssertionError):
                report = salvage(self.inv, [archive], expect=pin, output=self.output)
            self.assertEqual(report["code"], "pin-mismatch")
        self.assertFalse(self.output.exists())

    def test_unsafe_archive_or_bad_directory_blocks_whole_run(self):
        path = self.root / "bad.zip"
        for name, kind in [
            ("../bad", stat.S_IFREG),
            ("link", stat.S_IFLNK),
            ("/absolute", stat.S_IFREG),
        ]:
            with zipfile.ZipFile(path, "w") as z:
                info = zipfile.ZipInfo(name)
                info.external_attr = kind << 16
                z.writestr(info, b"")
            self.assertEqual(self.repair(self.source, path)["status"], "blocked")
        path.write_bytes(self.damaged[0].read_bytes()[:-5])
        self.assertEqual(self.repair(self.source, path)["status"], "blocked")
        self.assertFalse(self.output.exists())

    def test_cli_default_dry_run_and_limits(self):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            code = main(["salvage", str(self.inv), *map(str, self.damaged), "--expect", self.pin])
        self.assertEqual((code, json.loads(text.getvalue())["status"]), (0, "ready"))
        with patch("tools.salvage_zip.MAX_PAYLOAD", 2):
            self.assertEqual(self.repair(self.source)["status"], "blocked")
        self.assertFalse(self.output.exists())
