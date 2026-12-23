import hashlib
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools.verify import docker_args, verify

IMAGE = "sha256:" + "a" * 64


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = Path(self.tmp.name) / "test.lifeboat"

    def make(
        self, payload=b"print(42)\n", *, path="main.py", extra=None, sensitive=False, bad_hash=False
    ):
        row = {
            "path": path,
            "bytes": len(payload),
            "sha256": "0" * 64 if bad_hash else hashlib.sha256(payload).hexdigest(),
        }
        m = {
            "schema": "lifeboat.bundle.v1",
            "files": [row],
            "omitted": [],
            "sensitiveFilesIncluded": sensitive,
        }
        with zipfile.ZipFile(self.bundle, "w") as z:
            z.writestr("lifeboat.json", json.dumps(m))
            z.writestr("project/" + path, payload)
            if extra:
                z.writestr(extra, b"x")

    def test_valid_not_executed(self):
        self.make()
        r = verify(self.bundle)
        self.assertEqual(r["integrity"]["status"], "passed")
        self.assertEqual(r["execution"]["status"], "not-run")

    def test_hash_mismatch(self):
        self.make(bad_hash=True)
        self.assertEqual(verify(self.bundle)["integrity"]["status"], "failed")

    def test_traversal(self):
        self.make(path="../escape")
        self.assertEqual(verify(self.bundle)["integrity"]["status"], "failed")

    def test_extra(self):
        self.make(extra="project/extra")
        self.assertEqual(verify(self.bundle)["integrity"]["status"], "failed")

    def test_case_conflict(self):
        self.make(extra="project/MAIN.PY")
        self.assertEqual(verify(self.bundle)["integrity"]["status"], "failed")

    def test_sensitive_blocked(self):
        self.make(sensitive=True)
        with patch("tools.verify.execute") as run:
            self.assertEqual(
                verify(self.bundle, "python-test", IMAGE)["execution"]["status"], "blocked"
            )
            run.assert_not_called()

    def test_docker_missing(self):
        self.make()
        with patch("tools.verify.shutil.which", return_value=None):
            self.assertEqual(
                verify(self.bundle, "python-test", IMAGE)["execution"]["status"], "blocked"
            )

    def test_execution_result_distinct(self):
        self.make()
        with patch("tools.verify.execute", return_value={"status": "failed", "exit_code": 1}):
            r = verify(self.bundle, "python-test", IMAGE)
            self.assertEqual(r["integrity"]["status"], "passed")
            self.assertEqual(r["execution"]["status"], "failed")

    @unittest.skipUnless(os.name == "posix", "POSIX directory permissions")
    def test_restrictive_umask_keeps_host_private_and_bind_readable(self):
        self.make(path="dir/nested/main.py")

        def check(source, *args):
            self.assertEqual(source.parent.stat().st_mode & 0o077, 0)
            for p in (source, source / "dir", source / "dir/nested"):
                self.assertEqual(p.stat().st_mode & 0o777, 0o755)
            self.assertEqual((source / "dir/nested/main.py").stat().st_mode & 0o777, 0o644)
            return {"status": "passed"}

        mask = os.umask(0o077)
        try:
            with patch("tools.verify.execute", side_effect=check):
                self.assertEqual(
                    verify(self.bundle, "python-compile", IMAGE)["execution"]["status"], "passed"
                )
        finally:
            os.umask(mask)

    def test_args(self):
        a = docker_args(Path("/tmp/test"), IMAGE, "python-test", "test")
        for f in (
            "--network=none",
            "--read-only",
            "--pull=never",
            "--cap-drop=ALL",
            "--user=65534:65534",
        ):
            self.assertIn(f, a)
        self.assertIn("type=bind,src=/tmp/test,dst=/input,readonly", a)
        with self.assertRaises(ValueError):
            docker_args(Path("/tmp/test"), "python:latest", "python-test", "test")


if __name__ == "__main__":
    unittest.main()
