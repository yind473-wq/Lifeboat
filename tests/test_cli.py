import contextlib
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import audit_repository, execute_bundle, verify_bundle, verify_handoff
from tools.cli import main


class SDKTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundle = self.root / "project.lifeboat"
        data = b"print('fixture')\n"
        manifest = {
            "schema": "lifeboat.bundle.v1",
            "name": "fixture",
            "sensitiveFilesIncluded": False,
            "omitted": [],
            "files": [
                {"path": "main.py", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            ],
        }
        with zipfile.ZipFile(self.bundle, "w") as z:
            z.writestr("lifeboat.json", json.dumps(manifest))
            z.writestr("project/main.py", data)
        self.sidecar = self.root / "handoff.json"
        raw = self.bundle.read_bytes()
        self.sidecar.write_text(
            json.dumps(
                {
                    "schema": "lifeboat.handoff.v1",
                    "createdAt": "2026-12-17T00:00:00Z",
                    "bundle": {
                        "name": "project.lifeboat",
                        "bytes": len(raw),
                        "sha256": hashlib.sha256(raw).hexdigest(),
                    },
                    "context": dict.fromkeys(
                        ["goal", "decisions", "completed", "pending", "checks"], ""
                    ),
                    "frameworks": [],
                    "verification": {
                        "integrity": "not-independently-verified",
                        "execution": "not-run",
                    },
                    "authenticity": "not-established",
                }
            ),
            encoding="utf-8",
        )

    def call(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(map(str, args)))
        return code, json.loads(out.getvalue())

    def test_verify_sdk_no_execution(self):
        with patch("tools.verify.execute", side_effect=AssertionError("execution forbidden")):
            r = verify_bundle(self.bundle)
        self.assertEqual(r["integrity"]["status"], "passed")
        self.assertEqual(r["execution"]["status"], "not-run")

    def test_verify_cli_and_missing_file(self):
        self.assertEqual(self.call("verify", self.bundle)[0], 0)
        code, report = self.call("verify", self.root / "missing")
        self.assertEqual(code, 1)
        self.assertEqual(report["integrity"]["status"], "failed")

    def test_handoff_sdk_and_cli(self):
        self.assertEqual(verify_handoff(self.bundle, self.sidecar)["binding"], "passed")
        self.assertEqual(self.call("handoff", self.bundle, self.sidecar)[0], 0)

    def test_compacting_preserves_logical_id_but_not_the_handoff_binding(self):
        pin = self.call("inventory", self.bundle)[1]["inventory_id"]
        copy = self.root / "small.lifeboat"
        self.assertEqual(self.call("compact", self.bundle, "--expect", "bad")[0], 1)
        args = ("compact", self.bundle, "--expect", pin)
        self.assertEqual(self.call(*args)[1]["status"], "ready")
        code, report = self.call(*args, "--output", copy)
        self.assertEqual((code, report["status"]), (0, "saved"))
        self.assertEqual(self.call("inventory", copy)[1]["inventory_id"], pin)
        self.assertEqual(self.call("handoff", copy, self.sidecar)[1]["binding"], "failed")
        self.assertEqual(self.call("handoff", self.bundle, self.sidecar)[1]["binding"], "passed")

    def test_handoff_tamper(self):
        self.sidecar.write_text("{}", encoding="utf-8")
        self.assertEqual(self.call("handoff", self.bundle, self.sidecar)[0], 1)

    def test_audit_blocked(self):
        # Ensure no parent Git repository can be discovered by the missing path.
        self.assertEqual(audit_repository(self.root / "missing")["audit"]["status"], "blocked")
        self.assertEqual(self.call("audit", "--repo", self.root / "missing")[0], 1)

    def test_audit_warning_exit_policy(self):
        def git(*args):
            subprocess.run(
                ["git", "-C", str(self.root), *args],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        git("init", "-q")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "test@example.invalid")
        (self.root / "package.json").write_text("{}", encoding="utf-8")
        git("add", "package.json")
        git("commit", "-qm", "fixture")
        code, r = self.call("audit", "--repo", self.root)
        self.assertEqual(code, 0)
        self.assertEqual(r["audit"]["status"], "attention")
        self.assertEqual(self.call("audit", "--repo", self.root, "--fail-on", "warnings")[0], 1)

    def test_explicit_execution_validation(self):
        with self.assertRaises(ValueError):
            execute_bundle(self.bundle, profile="unknown", image="x")
        with self.assertRaises(ValueError):
            execute_bundle(self.bundle, profile="python-compile", image="x", timeout=0)

    def test_explicit_execution_failure_exit(self):
        with patch(
            "tools.cli.execute_bundle",
            return_value={"integrity": {"status": "passed"}, "execution": {"status": "blocked"}},
        ):
            code, _ = self.call(
                "execute", self.bundle, "--profile", "python-compile", "--image", "x"
            )
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
