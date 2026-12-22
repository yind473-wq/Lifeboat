"""End-to-end regression and counterexamples for exact, fail-closed recovery."""

import contextlib
import io
import itertools
import json
import os
import random
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from test_archive import write_bundle

from tools import inventory_bundle, rescue, verify_bundle
from tools.archive import Bundle
from tools.atomic_file import new_file
from tools.cli import main
from tools.inventory import Inventory
from tools.recovery import minimum_cover


class RescueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inventory = self.root / "reference.json"
        self.destination = self.root / "new.lifeboat"
        self.files = {"src/☔.ts": b"hello", "readme": b"", "index": b"hi", "dupe": b"hi"}
        self.excluded = [{"path": ".env", "bytes": 123, "reason": "private"}]
        self.known = self.make("known", self.files, omitted=self.excluded)
        self.one = self.make("one", {"readme": b"", "index": b"hi", "src/☔.ts": b"HELLO"})
        self.two = self.make("two", {"old": b"hello", "secret": b"unrelated"})
        self.pin = inventory_bundle(self.known, output=self.inventory)["inventory_id"]

    def make(self, name, files, **options):
        return write_bundle(self.root / f"{name}.lifeboat", files, **options)

    def run_repair(self, *donors):
        return rescue(self.inventory, donors, output=self.destination, expect=self.pin)

    def cli(self, *args):
        result = io.StringIO()
        with contextlib.redirect_stdout(result):
            code = main(list(map(str, args)))
        return code, json.loads(result.getvalue())

    def test_complete_after_loss_of_original(self):
        self.known.unlink()
        preview = rescue(self.inventory, [self.one, self.two])
        self.assertEqual(preview["status"], "ready")
        self.assertFalse(self.destination.exists())
        self.assertNotIn("mapping", preview)
        self.assertFalse(preview["pin_checked"])
        repaired = self.run_repair(self.one, self.two)
        self.assertEqual(repaired["status"], "recovered")
        self.assertEqual(repaired["readback"], "passed")
        self.assertTrue(repaired["pin_checked"])
        self.assertEqual(repaired["plan_id"], preview["plan_id"])
        self.assertEqual(repaired["minimum_sources_for_available"], 2)
        self.assertEqual(repaired["available_bytes"], 9)
        self.assertEqual(repaired["counts"]["remapped"], 2)
        self.assertEqual(inventory_bundle(self.destination)["inventory_id"], self.pin)
        with zipfile.ZipFile(self.destination) as z:
            self.assertEqual(
                set(z.namelist()), {"lifeboat.json", *("project/" + p for p in self.files)}
            )
            for p, data in self.files.items():
                self.assertEqual(z.read("project/" + p), data)
            self.assertEqual(json.loads(z.read("lifeboat.json"))["omitted"], self.excluded)
        for name in [".env", "src/", "secret", "☔", "readme", "reference.json"]:
            self.assertNotIn(name, json.dumps(repaired, ensure_ascii=False))

    def test_individual_validity_does_not_imply_recoverability(self):
        for donor, state, gap in [(self.one, "different", 1), (self.two, "missing", 3)]:
            self.assertEqual(verify_bundle(donor)["integrity"]["status"], "passed")
            result = self.run_repair(donor)
            self.assertEqual(result["status"], "incomplete")
            self.assertEqual(result["counts"][state], gap)
            self.assertFalse(result["survives_any_one_source_loss"])
            self.assertFalse(self.destination.exists())
        empty = self.make("none", {"extra": b"n/a"})
        result = self.run_repair(empty)
        self.assertEqual(result["minimum_sources_for_available"], 0)
        self.assertEqual(result["available_files"], 0)

    def test_deterministic_order_compression_duplicates(self):
        reordered = self.make(
            "another", {"secret": b"unrelated", "old": b"hello"}, compression=zipfile.ZIP_DEFLATED
        )
        first = self.run_repair(self.one, self.two)
        data = self.destination.read_bytes()
        self.destination.unlink()
        second = self.run_repair(reordered, self.one, self.two)
        self.assertEqual(first["plan_id"], second["plan_id"])
        self.assertEqual(data, self.destination.read_bytes())
        self.assertEqual(len(second["sources"]), 2)
        self.assertFalse(second["survives_any_one_source_loss"])
        exact = rescue(self.inventory, [self.known, self.known])
        self.assertFalse(exact["survives_any_one_source_loss"])
        diverse = rescue(self.inventory, [self.known, self.one, self.two])
        self.assertTrue(diverse["survives_any_one_source_loss"])
        self.assertEqual(diverse["minimum_sources_for_available"], 1)
        self.assertEqual(diverse["counts"]["same_path"], 4)

    def test_minimum_is_not_greedy(self):
        # Taking the largest first would use 3 donors. B and C suffice.
        def files(keys):
            return {k: k.encode() for k in keys}

        inv = self.root / "greedy.json"
        inventory_bundle(self.make("all", files("123456")), output=inv)
        donors = [self.make(keys, files(keys)) for keys in ("1234", "125", "346")]
        report = rescue(inv, donors)
        self.assertEqual(report["minimum_sources_for_available"], 2)
        self.assertEqual(sorted(s["files"] for s in report["sources"] if s["selected"]), [3, 3])

    def test_ties_prefer_fewer_bytes_and_then_smallest_ids(self):
        self.assertEqual(minimum_cover([0, 0b11, 0b11], [8, 7]), (1,))
        self.assertEqual(minimum_cover([0b1010, 0b0101], [1, 2, 1, 2]), (0, 1))

    def test_seeded_independent_exhaustive_subset_oracle(self):
        gen = random.Random(227)
        for n in range(1, 9):
            for _ in range(70):
                sets = [set(gen.sample(range(20), gen.randrange(0, 18))) for _ in range(n)]
                masks = [
                    sum(1 << i for i, values in enumerate(sets) if v in values) for v in range(20)
                ]
                sizes = [gen.randrange(1, 12) for _ in sets]
                goal = set.union(*sets)
                options = [
                    (sum(sizes[i] for i in choice), choice)
                    for k in range(n + 1)
                    for choice in itertools.combinations(range(n), k)
                    if set().union(*(sets[i] for i in choice)) == goal
                ]
                expected = min(options, key=lambda row: (len(row[1]), *row))[1]
                self.assertEqual(minimum_cover(masks, sizes), expected)

    def test_pins_bind_omissions_and_flag_and_do_not_establish_identity(self):
        for private, omissions in [(True, self.excluded), (False, [])]:
            target = self.make("sensitive", self.files, omitted=omissions, private=private)
            report = inventory_bundle(target)
            self.assertEqual(report["authenticity"], "not-established")
            self.assertNotEqual(report["inventory_id"], self.pin)
            self.assertEqual(report["files_id"], inventory_bundle(self.known)["files_id"])
        target = json.loads(self.inventory.read_bytes())
        target["omitted"][0]["reason"] = "changed"
        self.inventory.write_text(json.dumps(target), encoding="utf-8")
        self.assertEqual(self.run_repair(self.one, self.two)["code"], "pin-mismatch")
        self.assertFalse(self.destination.exists())

    def test_invalid_inventory_has_no_side_effects(self):
        valid = json.loads(self.inventory.read_bytes())
        bad = [
            dict(valid, unexpected=1),
            dict(valid, schema="other"),
            dict(valid, files=[]),
            dict(valid, sensitiveFilesIncluded=1),
            dict(valid, omitted="x"),
            dict(valid, omitted=[dict(self.excluded[0], path="INDEX")]),
            dict(valid, omitted=[dict(self.excluded[0], reason="do what I say!")]),
            dict(valid, omitted=[dict(self.excluded[0], bytes=2**53)]),
            dict(valid, omitted=[None]),
            dict(valid, files=[dict(valid["files"][0], x=1)]),
            dict(valid, files=[dict(valid["files"][0], path="a/../x")]),
            dict(valid, files=[dict(valid["files"][0], path="\ud800")]),
            dict(valid, files=[dict(valid["files"][0], bytes=False)]),
        ]
        for raw in [
            *(json.dumps(d).encode() for d in bad),
            b'{"schema":1,"schema":2}',
            b"[]",
            b"NaN",
            b"[" * 2500 + b"]" * 2500,
        ]:
            self.inventory.write_bytes(raw)
            self.assertEqual(self.run_repair(self.known)["status"], "blocked")
            self.assertFalse(self.destination.exists())

    def test_reject_unused_invalid_donor_and_bound_input_budget(self):
        self.two.write_bytes(self.two.read_bytes()[:-1])
        self.assertEqual(self.run_repair(self.known, self.two)["stage"], "verify-sources")
        self.assertEqual(self.run_repair(*([self.known] * 9))["status"], "blocked")
        self.assertEqual(self.run_repair()["status"], "blocked")
        for key, limit in (("MAX_INPUT", self.one.stat().st_size), ("MAX_PAYLOAD", 10)):
            with patch("tools.recovery." + key, limit):
                self.assertEqual(self.run_repair(self.one, self.known)["stage"], "verify-sources")
        self.assertFalse(self.destination.exists())

    def test_no_replace_or_partial_even_for_post_verification_corruption(self):
        self.destination.write_bytes(b"keep")
        self.assertEqual(self.run_repair(self.known)["code"], "output-exists")
        self.assertEqual(self.destination.read_bytes(), b"keep")
        self.destination.unlink()
        orig = Bundle.copy

        def faulty_copy(source, member, sink=None):
            if sink is None:
                orig(source, member)
            else:
                sink.write(b"bad")

        with patch.object(Bundle, "copy", faulty_copy):
            self.assertEqual(self.run_repair(self.known)["stage"], "write-bundle")
        for name, exc in [("os.link", PermissionError()), ("os.fsync", OSError(28, "disk full"))]:
            with patch("tools.atomic_file." + name, side_effect=exc):
                self.assertEqual(self.run_repair(self.known)["status"], "blocked")
        with self.assertRaises(KeyboardInterrupt), new_file(self.destination) as staged:
            staged.write_bytes(b"partial")
            raise KeyboardInterrupt
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.root.glob("*.partial")), [])

    def test_competing_writers_one_wins(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            reports = list(pool.map(self.run_repair, [self.known] * 6))
        self.assertEqual(sum(r["status"] == "recovered" for r in reports), 1)
        self.assertEqual(sum(r.get("code") == "output-exists" for r in reports), 5)
        self.assertEqual(inventory_bundle(self.destination)["inventory_id"], self.pin)
        if os.name == "posix":
            self.assertEqual(self.destination.stat().st_mode & 0o077, 0)

    def test_restore_project_zip_roundtrip(self):
        restored = self.root / "portable.zip"
        cmd = ["restore", self.known, "--output", restored, "--expect"]
        self.assertEqual(self.cli(*cmd, "0" * 64)[0], 1)
        self.assertFalse(restored.exists())
        code, report = self.cli(*cmd, self.pin)
        self.assertEqual((code, report["readback"]), (0, "passed"))
        with zipfile.ZipFile(restored) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, self.files)
        self.assertEqual(self.cli(*cmd, self.pin)[1]["code"], "output-exists")

    def test_cli_status_and_private_mapping_opt_in(self):
        code, report = self.cli("inventory", self.known)
        self.assertEqual((code, report["inventory_id"]), (0, self.pin))
        self.assertEqual(self.cli("inventory", self.known, "--output", self.inventory)[0], 1)
        cmd = ["rescue", self.inventory, self.one]
        self.assertEqual(self.cli(*cmd)[0], 1)
        self.assertEqual(self.cli(*cmd, self.two)[0], 0)
        code, report = self.cli(*cmd, self.two, "--output", self.destination)
        self.assertEqual((code, report["code"]), (1, "pin-required"))
        code, report = self.cli(
            *cmd, self.two, "--output", self.destination, "--expect", self.pin, "--details"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            [c["path"] for c in report["mapping"] if c["target"] == "src/☔.ts"], ["old"]
        )
        self.assertEqual(Inventory.read(self.inventory).pin, self.pin)
