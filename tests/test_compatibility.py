import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.verify import verify


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = Path(t.name) / "project.lifeboat"

    def bundle(self, paths, raw=None):
        data = b"test"
        manifest = {
            "schema": "lifeboat.bundle.v1",
            "files": [
                {"path": p, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                for p in paths
            ],
            "omitted": [],
        }
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("lifeboat.json", json.dumps(manifest) if raw is None else raw)
            for p in paths:
                z.writestr("project/" + p, data)
        return verify(self.path)["integrity"]["status"]

    def test_legacy_unicode(self):
        self.assertEqual(self.bundle(["中文/文件.txt", "中文/其他.txt"]), "passed")

    def test_directory_case_collision(self):
        self.assertEqual(self.bundle(["Dir/a", "dir/b"]), "failed")

    def test_file_directory_collision(self):
        self.assertEqual(self.bundle(["foo", "foo/bar"]), "failed")

    def test_duplicate_key(self):
        self.assertEqual(
            self.bundle([], '{"schema":"lifeboat.bundle.v1","files":[],"omitted":[],"omitted":[]}'),
            "failed",
        )

    def test_non_json_constant(self):
        self.assertEqual(
            self.bundle([], '{"schema":"lifeboat.bundle.v1","files":[],"omitted":[],"extra":NaN}'),
            "failed",
        )

    def test_invalid_paths(self):
        for path in ["a/../b", "/a", "a//b", "a/./b", "a:b", "a\\b"]:
            with self.subTest(path=path):
                self.assertEqual(self.bundle([path]), "failed")

    def test_deep_json(self):
        self.assertEqual(self.bundle([], "[" * 3000 + "0" + "]" * 3000), "failed")


if __name__ == "__main__":
    unittest.main()
