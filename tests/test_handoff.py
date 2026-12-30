import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.handoff import check


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bundle = Path(self.temp.name) / "project.lifeboat"
        self.sidecar = Path(self.temp.name) / "handoff.json"
        data = b"hello"
        manifest = {
            "schema": "lifeboat.bundle.v1",
            "files": [{"path": "x.txt", "bytes": 5, "sha256": hashlib.sha256(data).hexdigest()}],
            "omitted": [],
        }
        with zipfile.ZipFile(self.bundle, "w") as z:
            z.writestr("lifeboat.json", json.dumps(manifest))
            z.writestr("project/x.txt", data)
        self.record = {
            "schema": "lifeboat.handoff.v1",
            "createdAt": "2026-12-17T00:00:00Z",
            "bundle": {},
            "context": dict.fromkeys(["goal", "decisions", "completed", "pending", "checks"], ""),
            "frameworks": [],
            "verification": {"integrity": "not-independently-verified", "execution": "not-run"},
            "authenticity": "not-established",
        }
        self.bind()

    def bind(self):
        data = self.bundle.read_bytes()
        self.record["bundle"] = {
            "name": "project.lifeboat",
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        self.save()

    def save(self):
        self.sidecar.write_text(json.dumps(self.record))

    def test_valid(self):
        r = check(self.bundle, self.sidecar)
        self.assertNotIn("files", r)
        self.assertNotIn("omitted", r)
        self.assertEqual(
            (r["binding"], r["integrity"], r["execution"]), ("passed", "passed", "not-run")
        )

    def test_wrong_bundle(self):
        self.bundle.write_bytes(b"other")
        self.assertEqual(check(self.bundle, self.sidecar)["binding"], "failed")

    def test_rebound_invalid_zip(self):
        self.bundle.write_bytes(b"other")
        self.bind()
        r = check(self.bundle, self.sidecar)
        self.assertEqual((r["binding"], r["integrity"]), ("passed", "failed"))

    def test_false_claim(self):
        self.record["verification"]["execution"] = "passed"
        self.save()
        self.assertEqual(check(self.bundle, self.sidecar)["binding"], "failed")

    def test_duplicate_key(self):
        self.sidecar.write_text('{"schema":"a","schema":"b"}')
        self.assertEqual(check(self.bundle, self.sidecar)["binding"], "failed")

    def test_oversized_context(self):
        self.record["context"]["goal"] = "a" * 4001
        self.save()
        self.assertEqual(check(self.bundle, self.sidecar)["binding"], "failed")

    def test_not_authentication(self):
        self.record["context"]["goal"] = "altered notes"
        self.save()
        self.assertEqual(check(self.bundle, self.sidecar)["authenticity"], "not-established")
