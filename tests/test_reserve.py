"""A saved reserve must survive independent deletion trials, including itself."""

import contextlib
import io
import json
import random
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_archive import write_bundle

from tools import inventory_bundle, rescue, reserve
from tools.cli import main


class ReserveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = {"old": b"common", "moved": b"x", "copy": b"x", "empty": b""}
        self.a = write_bundle(
            self.root / "a",
            {"old": b"common", "oldname": b"x", "copy": b"x", "extra": b"ignore me"},
        )
        self.b = write_bundle(self.root / "b", {"old": b"common", "empty": b""})
        self.c = write_bundle(self.root / "c", self.files)
        self.inv = self.root / "original.json"
        self.pin = inventory_bundle(self.c, output=self.inv)["inventory_id"]
        self.out = self.root / "reserve.lifeboat"

    def save(self, *paths):
        return reserve(self.inv, list(paths), expect=self.pin, output=self.out)

    def loss_trials(self, inputs):
        for i in range(len(inputs)):
            survivors = [path for j, path in enumerate(inputs) if j != i]
            out = self.root / f"repaired-{i}"
            receipt = rescue(self.inv, survivors, expect=self.pin, output=out)
            self.assertEqual(receipt["status"], "recovered")
            with zipfile.ZipFile(out) as archive:
                rebuilt = {
                    n[8:]: archive.read(n) for n in archive.namelist() if n.startswith("project/")
                }
            self.assertEqual(rebuilt, self.files)
            out.unlink()

    def test_independent_physical_losses(self):
        self.c.unlink()
        preview = reserve(self.inv, [self.a, self.b], expect=self.pin, details=True)
        self.assertEqual(preview["status"], "ready")
        self.assertEqual(preview["exposed_paths"], ["copy", "empty", "moved"])
        self.assertFalse(self.out.exists())
        summary = self.save(self.a, self.b)
        self.assertNotIn("oldname", json.dumps(summary))
        self.assertEqual(summary["loss_plans_verified"], 3)
        self.assertEqual(summary["exposed_files"], 3)
        self.assertEqual(summary["reserve_objects"], 2)
        self.assertEqual(summary["reserve_bytes"], 1)
        self.assertEqual(preview["archive_bytes"], self.out.stat().st_size)
        self.assertTrue(inventory_bundle(self.out)["sensitive_files_included"])
        with zipfile.ZipFile(self.out) as archive:
            keys = [n for n in archive.namelist() if n != "lifeboat.json"]
            self.assertTrue(all(n.startswith("project/lifeboat-reserve-") for n in keys))
            self.assertCountEqual([archive.read(n) for n in keys], [b"", b"x"])
        self.loss_trials([self.a, self.b, self.out])
        self.assertTrue(
            rescue(self.inv, [self.a, self.b, self.out])["survives_any_one_source_loss"]
        )
        first = self.out.read_bytes()
        self.out.unlink()
        self.assertEqual(self.save(self.b, self.a, self.a)["distinct_sources"], 2)
        self.assertEqual(first, self.out.read_bytes())

    def test_protected_incomplete_or_untrusted_do_not_create(self):
        self.assertEqual(self.save(self.a, self.a)["status"], "incomplete")
        self.assertEqual(self.save(self.a, self.b, self.c)["status"], "already-covered")
        self.assertEqual(self.save(*([self.c] * 8))["status"], "blocked")
        self.assertEqual(self.save(self.c, self.inv)["status"], "blocked")
        with patch("tools.protection.open_donors", side_effect=AssertionError):
            self.assertEqual(
                reserve(self.inv, [self.c], expect="wrong", output=self.out)["code"], "pin-mismatch"
            )
        self.assertFalse(self.out.exists())

    def test_readback_failure_and_budget_guard(self):
        with patch("tools.protection.check_losses", side_effect=ValueError):
            self.assertEqual(self.save(self.c)["stage"], "check-losses")
        with patch("tools.recovery.MAX_PAYLOAD", sum(map(len, self.files.values()))):
            self.assertEqual(self.save(self.c)["code"], "combined-limit")
        with patch("tools.recovery.MAX_INPUT", self.c.stat().st_size):
            self.assertEqual(self.save(self.c)["code"], "combined-limit")
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob("*.partial")))
        self.out.write_bytes(b"previous backup")
        self.assertEqual(self.save(self.c)["code"], "output-exists")
        self.assertEqual(self.out.read_bytes(), b"previous backup")

    def test_cli_and_synthetic_name_collision(self):
        only = write_bundle(
            self.root / "only", {"lifeboat-reserve-0/0000.bin": b"", "b": b"x", "c": b"common"}
        )
        with contextlib.redirect_stdout(io.StringIO()) as result:
            status = main(
                [
                    "reserve",
                    str(self.inv),
                    str(only),
                    "--expect",
                    self.pin,
                    "--output",
                    str(self.out),
                ]
            )
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(result.getvalue())["loss_plans_verified"], 2)
        self.loss_trials([only, self.out])
        with zipfile.ZipFile(self.out) as archive:
            self.assertIn("project/lifeboat-reserve-1/0000.bin", archive.namelist())

    def test_seeded_minimal_byte_oracle(self):
        rng = random.Random(8465)
        for n in range(1, 8):
            for _ in range(4):
                content = [{f"noise{i}": b"foreign"} for i in range(n)]
                for name, raw in self.files.items():
                    for i in rng.sample(range(n), rng.randint(1, n)):
                        content[i][name] = raw
                donors = [write_bundle(self.root / f"src{i}", d) for i, d in enumerate(content)]
                exposed = {
                    v for v in self.files.values() if sum(v in d.values() for d in content) == 1
                }
                report = self.save(*donors)
                if not exposed:
                    self.assertEqual(report["status"], "already-covered")
                    continue
                self.assertEqual(report["reserve_objects"], len(exposed))
                self.assertEqual(report["reserve_bytes"], sum(map(len, exposed)))
                self.loss_trials([*donors, self.out])
                self.out.unlink()
