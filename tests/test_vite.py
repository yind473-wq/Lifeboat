import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tools import vite_contract
from tools.cli import main
from tools.contract import Contract
from tools.vite import from_vite


class ViteTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {
            "index.html": {
                "file": "a.js",
                "isEntry": True,
                "imports": ["shared"],
                "dynamicImports": ["popup"],
                "css": ["base.css"],
            },
            "admin.ts": {"file": "admin.js", "isEntry": True, "imports": ["shared"]},
            "shared": {"file": "lib.js", "assets": ["logo.png"]},
            "popup": {"file": "popup.js", "imports": ["shared"]},
            "spare": {"file": "unreferenced.js"},
        }

    def test_only_reachable_assets_and_shortest_impact(self):
        c = Contract.parse(from_vite(self.manifest, "site"))
        self.assertEqual(c.roots, ("site/admin.js", "site/index.html"))
        self.assertEqual(len(c.edges), 7)
        available = {
            "site/" + p
            for p in ("admin.js", "index.html", "a.js", "base.css", "lib.js", "popup.js")
        }
        r = c.evaluate(available, details=True)
        self.assertEqual(r["affected_entrypoints"], 2)
        self.assertEqual(r["unavailable_paths"], ["site/logo.png"])
        self.assertEqual(c.evaluate(available | {"site/logo.png"})["status"], "passed")

    def test_reject_unbounded_and_unresolved_references(self):
        for change in (
            {"file": "../bad"},
            {"imports": "wrong"},
            {"dynamicImports": ["absent"]},
            {"isEntry": 1},
            {"css": ["https://example.invalid/x"]},
            {"assets": ["x"] * 10001},
        ):
            raw = {**self.manifest, "index.html": {**self.manifest["index.html"], **change}}
            with self.assertRaises(ValueError):
                from_vite(raw)
        for invalid in (None, {}, [], {"test": {}}, {"key": {"file": "normal"}}):
            with self.assertRaises(ValueError):
                from_vite(invalid)

    def test_command_writes_only_new_contracts(self):
        with tempfile.TemporaryDirectory() as d:
            manifest, output = Path(d) / "manifest", Path(d) / "site.json"
            manifest.write_text(json.dumps(self.manifest))
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                code = main(["contract", "--vite", str(manifest), "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(text.getvalue())["contract_id"], Contract.read(output).pin)
            self.assertEqual(vite_contract(manifest, output=output)["code"], "output-exists")
