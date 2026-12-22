"""Exercise real GitHub entrypoints in isolated Python outside the action tree."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ActionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        for args in [
            ("init", "-q"),
            ("config", "user.email", "fixture@example.invalid"),
            ("config", "user.name", "Fixture"),
        ]:
            self.git(*args)
        (self.repo / "README.md").write_text("actual data", encoding="utf-8")
        (self.repo / "tools.py").write_text(
            "raise RuntimeError('imported project code')", encoding="utf-8"
        )
        (self.repo / "check.json").write_text(
            json.dumps(
                {"schema": "lifeboat.contract.v1", "entrypoints": ["README.md"], "edges": []}
            ),
            encoding="utf-8",
        )
        self.git("add", ".")
        self.git("commit", "-qm", "synthetic action test")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def run_action(self, path, *args, contract="", strict="false", pin="unbound"):
        env = {
            **os.environ,
            "GITHUB_WORKSPACE": str(self.repo),
            "PYTHONPATH": str(self.repo),
            "LIFEBOAT_CONTRACT": contract,
            "LIFEBOAT_STRICT": strict,
            "LIFEBOAT_EXPECT_CONTRACT": pin,
        }
        run = subprocess.run(
            [sys.executable, "-I", str(ROOT / path), *args],
            env=env,
            cwd=self.repo,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return run.returncode, json.loads(run.stdout)

    def test_isolated_audit_and_drill(self):
        code, audit = self.run_action("tools/audit.py", "--repo", ".")
        self.assertEqual((code, audit["audit"]["status"]), (0, "clear"))
        code, report = self.run_action("drill/run.py", contract="check.json", strict="true")
        self.assertEqual((code, report["status"]), (0, "passed"))
        self.assertEqual(report["comparison"]["exact"], 3)
        self.assertEqual(report["contract"]["required_files"], 1)
        self.assertNotIn("tools.py", json.dumps(report))

    def test_pinned_contract_cannot_be_replaced_by_project(self):
        def rehearse(pin="unbound"):
            return self.run_action("drill/run.py", contract="check.json", pin=pin)

        _, first = rehearse()
        pin = first["contract"]["contract_id"]
        self.assertFalse(first["contract_pin_checked"])
        self.assertTrue(rehearse(pin)[1]["contract_pin_checked"])
        contract = self.repo / "check.json"
        contract.write_bytes(contract.read_bytes().replace(b"README.md", b"tools.py"))
        self.assertEqual(rehearse()[0], 0)
        for value in (pin, ""):
            code, report = rehearse(value)
            self.assertEqual((code, report["code"]), (1, "contract-pin-mismatch"))
            self.assertNotIn("commit", report)
            self.assertNotIn("tools.py", json.dumps(report))
            self.assertFalse(report["contract_pin_checked"])

    def test_invalid_composite_input_is_blocked(self):
        for options in (
            {"contract": "../check.json"},
            {"contract": "README.md"},
            {"strict": "unknown"},
        ):
            code, report = self.run_action("drill/run.py", **options)
            self.assertEqual((code, report["status"]), (1, "blocked"))
