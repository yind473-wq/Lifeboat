"""Recovery obligations remain separate from archive integrity and narrower scopes."""

import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_archive import write_bundle

from tools import inventory_bundle, rescue, triage, verify_bundle
from tools.cli import main
from tools.components import scoped_inventory
from tools.contract import Contract
from tools.inventory import Inventory


class ComponentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.original = self.root / "original.json"
        self.child = self.root / "component.json"
        self.contents = {
            "app/mobile": b"main",
            "shared/a": b"x",
            "lib": b"y",
            "desktop": b"gui",
            "icon": b"image",
            "extra": b"unreferenced",
        }
        self.parent = write_bundle(
            self.root / "good",
            self.contents,
            private=True,
            omitted=[{"path": ".env", "bytes": 12, "reason": "sensitive-name"}],
        )
        self.donor = write_bundle(
            self.root / "partial",
            {"original": b"main", "renamed": b"x", "lib": b"y", "desktop": b"gui", "icon": b"old"},
        )
        self.pin = inventory_bundle(self.parent, output=self.original)["inventory_id"]
        self.contract = self.root / "requirements.json"
        self.graph = {
            "schema": "lifeboat.contract.v1",
            "entrypoints": ["app/mobile", "desktop"],
            "edges": [
                ["app/mobile", "shared/a"],
                ["desktop", "shared/a"],
                ["desktop", "icon"],
                ["shared/a", "lib"],
                ["lib", "shared/a"],
            ],
        }
        self.contract.write_text(json.dumps(self.graph))
        self.signature = Contract.read(self.contract).pin

    def options(self):
        return {
            "contract": self.contract,
            "expect": self.pin,
            "expect_contract": self.signature,
            "entries": ["app/mobile"],
            "save_scope": self.child,
        }

    def test_exact_scope_proof_and_redaction(self):
        original = self.original.read_bytes()
        r = triage(self.original, [self.donor], contract=self.contract)
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["assessment"]["affected_entrypoints"], 1)
        self.assertFalse(r["inventory_pin_checked"])
        self.assertNotIn("app/mobile", json.dumps(r))
        self.assertNotIn("icon", json.dumps(r))
        r = triage(self.original, [self.donor], contract=self.contract, details=True)
        self.assertEqual(r["assessment"]["ready_entrypoints"], ["app/mobile"])
        self.assertEqual(r["assessment"]["witnesses"][0]["chain"], ["desktop", "icon"])
        saved = triage(self.original, [self.donor], **self.options())
        self.assertEqual((saved["status"], saved["project_status"]), ("scope-saved", "incomplete"))
        self.assertEqual((saved["scope_files"], saved["outside_scope"]), (3, 3))
        self.assertNotEqual(saved["scope_inventory_id"], self.pin)
        self.assertEqual(self.original.read_bytes(), original)
        child = Inventory.read(self.child)
        self.assertEqual(child.pin, saved["scope_inventory_id"])
        self.assertTrue(child.private)
        self.assertEqual([f.path for f in child.files], ["app/mobile", "lib", "shared/a"])
        self.assertEqual(
            [o.reason for o in child.omitted], ["sensitive-name"] + 3 * ["outside-selected-scope"]
        )
        output = self.root / "restored.lifeboat"
        self.assertEqual(
            rescue(self.original, [self.donor], expect=self.pin, output=output)["status"],
            "incomplete",
        )
        self.assertEqual(
            rescue(self.child, [self.donor], expect=self.pin, output=output)["code"], "pin-mismatch"
        )
        self.assertFalse(output.exists())
        self.assertEqual(
            rescue(self.child, [self.donor], expect=child.pin, output=output)["status"], "recovered"
        )
        self.assertEqual(verify_bundle(output)["integrity"]["outside_selected_scope"], 3)
        with zipfile.ZipFile(output) as archive:
            for row in child.files:
                self.assertEqual(archive.read("project/" + row.path), self.contents[row.path])
        self.assertEqual(
            triage(self.original, [self.donor], **self.options())["code"], "output-exists"
        )

    def test_scope_does_not_hide_missing_dependencies(self):
        opts = self.options()
        for entrypoints in [["desktop"], ["app/mobile", "desktop"]]:
            opts["entries"] = entrypoints
            self.assertEqual(triage(self.original, [self.donor], **opts)["status"], "incomplete")
        for path in [".env", "never-in-parent"]:
            self.graph["edges"].append(["app/mobile", path])
            self.contract.write_text(json.dumps(self.graph))
            graph = Contract.read(self.contract)
            with self.assertRaises(ValueError):
                scoped_inventory(Inventory.read(self.original), graph)
            item = triage(
                self.original, [self.parent], contract=self.contract, entries=["app/mobile"]
            )
            self.assertEqual((item["project_status"], item["status"]), ("ready", "incomplete"))
        self.assertFalse(self.child.exists())

    def test_invalid_and_missing_pins_block_before_inputs(self):
        for opts in (
            {"expect": None},
            {"expect_contract": None},
            {"entries": None},
            {"expect": "0" * 64},
            {"expect_contract": "0" * 64},
            {"entries": ["lib"]},
            {"entries": ["app/mobile", "app/mobile"]},
            {"entries": "app/mobile"},
        ):
            with patch("tools.components.rescue", side_effect=AssertionError):
                self.assertEqual(
                    triage(self.original, [self.donor], **{**self.options(), **opts})["status"],
                    "blocked",
                )
        self.assertEqual(
            triage(self.original, [self.contract], **self.options())["stage"], "inspect-sources"
        )
        self.assertFalse(self.child.exists())

    def test_salvage_explicit_and_cli(self):
        source = self.root / "test.zip"
        with zipfile.ZipFile(source, "w") as archive:
            for p, v in self.contents.items():
                archive.writestr("folder/" + p, v)
        self.assertEqual(
            triage(self.original, [source], contract=self.contract, allow_salvage=True)["code"],
            "pin-required",
        )
        args = [
            "triage",
            str(self.original),
            str(source),
            "--contract",
            str(self.contract),
            "--entry",
            "app/mobile",
            "--expect",
            self.pin,
            "--salvage",
        ]
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(args), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["source_integrity"], "not-established")
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["scope_files"], 3)
        self.assertFalse(self.child.exists())

    def test_selection_order_independent_and_does_not_change_root_set(self):
        opts = self.options()
        opts["save_scope"] = None
        results = []
        for entries in [["desktop", "app/mobile"], ["app/mobile", "desktop"]]:
            r = triage(self.original, [self.parent], **{**opts, "entries": entries})
            self.assertEqual(r["scope_files"], 5)
            results.append(r)
        self.assertEqual(results[0], results[1])
