"""The smaller copy must have the exact original manifest, not just matching content."""

import json
import os
import random
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_archive import write_bundle

from tools import compact_bundle, inventory_bundle, rescue, reserve, restore_bundle
from tools.archive import CHUNK
from tools.repack import write_copy


class CompactTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.output = self.root / "compact.lifeboat"
        self.files = {
            "中文/notes.md": b"quarterly record\n" * 44502,
            "unpredictable.bin": random.Random(808).randbytes(CHUNK + 97),
            "empty": b"",
        }
        self.source = write_bundle(
            self.root / "source.lifeboat",
            self.files,
            private=True,
            omitted=[{"path": "local.notes", "bytes": 5, "reason": "outside-selected-scope"}],
        )
        self.inv = self.root / "reference.json"
        self.pin = inventory_bundle(self.source, output=self.inv)["inventory_id"]

    def run_write(self):
        return compact_bundle(self.source, expect=self.pin, output=self.output)

    def test_data_dependent_choice_matches_preview_and_preserves_all_members(self):
        before = self.source.read_bytes()
        with patch("tools.repack.new_file", side_effect=AssertionError("no staging in preview")):
            preview = compact_bundle(self.source, expect=self.pin)
        self.assertEqual(preview["status"], "ready")
        self.assertEqual(preview["stored_entries"], 2)
        self.assertEqual(preview["deflated_entries"], 2)
        result = self.run_write()
        self.assertEqual(result, {**preview, "status": "saved", "readback": "passed"})
        self.assertEqual(self.output.stat().st_size, preview["candidate_bytes"])
        self.assertEqual(self.output.stat().st_size + result["savings_bytes"], len(before))
        self.assertEqual(before, self.source.read_bytes())
        if os.name == "posix":
            self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        self.assertEqual(inventory_bundle(self.output), inventory_bundle(self.source))
        with zipfile.ZipFile(self.source) as a, zipfile.ZipFile(self.output) as b:
            self.assertEqual(set(a.namelist()), set(b.namelist()))
            for name in a.namelist():
                self.assertEqual(a.read(name), b.read(name))
            self.assertEqual(b.getinfo("project/unpredictable.bin").compress_type, 0)
            self.assertEqual(b.getinfo("project/中文/notes.md").compress_type, 8)
        plain = self.root / "restored.zip"
        self.assertEqual(
            restore_bundle(self.output, expect=self.pin, output=plain)["status"], "restored"
        )
        with zipfile.ZipFile(plain) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, self.files)
        self.assertNotIn("notes", json.dumps(result))

    def test_without_savings_no_second_copy_and_no_claim_of_readback(self):
        self.run_write()
        unused = self.root / "again"
        second = compact_bundle(self.output, expect=self.pin, output=unused)
        self.assertEqual(second["status"], "unchanged")
        self.assertEqual(second["savings_bytes"], 0)
        self.assertNotIn("readback", second)
        self.assertFalse(unused.exists())

    def test_legacy_formatting_unknown_metadata_and_omissions_survive(self):
        with zipfile.ZipFile(self.source) as a:
            doc = json.loads(a.read("lifeboat.json"))
        doc["files"].reverse()
        doc["vendor"] = {"retained": "private metadata", "number": 5}
        doc.pop("sensitiveFilesIncluded")
        raw = json.dumps(doc, indent=3).encode() + b"\n"
        with zipfile.ZipFile(self.source, "w") as a:
            for name, d in self.files.items():
                a.writestr("project/" + name, d)
            a.writestr("lifeboat.json", raw)
        self.assertEqual(self.run_write()["status"], "saved")
        with zipfile.ZipFile(self.output) as b:
            self.assertEqual(b.read("lifeboat.json"), raw)

    def test_wrong_pin_corruption_and_no_overwrite(self):
        with patch("tools.repack.measure", side_effect=AssertionError):
            report = compact_bundle(self.source, expect="wrong", output=self.output)
            self.assertEqual(report["code"], "pin-mismatch")
        original = self.source.read_bytes()
        report = compact_bundle(self.source, expect=self.pin, output=self.source)
        self.assertEqual(report["code"], "output-exists")
        self.assertEqual(self.source.read_bytes(), original)
        self.source.write_bytes(original.replace(b"quarterly", b"Quarterly", 1))
        self.assertEqual(self.run_write()["stage"], "verify-source")
        self.assertFalse(self.output.exists())

    def test_tampered_staging_and_changed_source_hash_do_not_publish(self):
        def spoil(path, source, plan):
            write_copy(path, source, plan)
            raw = path.read_bytes()
            path.write_bytes(raw[:-1] + b"\x01")

        with patch("tools.repack.write_copy", side_effect=spoil):
            self.assertEqual(self.run_write()["stage"], "readback")
        with patch("tools.repack.hash_entry", return_value="different"):
            self.assertEqual(self.run_write()["stage"], "measure")
        with patch("tools.repack.write_copy", side_effect=PermissionError):
            self.assertEqual(self.run_write()["code"], "permission-denied")
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob("*.partial")))

    def test_compacted_reserve_remains_private_and_can_replace_a_loss(self):
        old = write_bundle(
            self.root / "previous", {"previous name": self.files["unpredictable.bin"]}
        )
        spare = self.root / "reserve"
        pin = reserve(self.inv, [self.source, old], expect=self.pin, output=spare)[
            "reserve_inventory_id"
        ]
        self.assertEqual(
            compact_bundle(spare, expect=self.pin, output=self.output)["status"], "blocked"
        )
        self.assertEqual(compact_bundle(spare, expect=pin, output=self.output)["status"], "saved")
        self.assertTrue(inventory_bundle(self.output)["sensitive_files_included"])
        restored = self.root / "fixed"
        r = rescue(self.inv, [old, self.output], expect=self.pin, output=restored)
        self.assertEqual(r["status"], "recovered")
        self.assertEqual(inventory_bundle(restored), inventory_bundle(self.source))
