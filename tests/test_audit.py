import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.audit import audit


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Fixture")

    def git(self, *args):
        subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def write(self, path, data):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")

    def codes(self):
        return {r["code"]: r["count"] for r in audit(self.repo)["issues"]}

    def test_clear_and_no_execution(self):
        self.write("README.md", "fixture")
        self.write("package.json", '{"packageManager":"npm@10","scripts":{"build":"exit 99"}}')
        self.write("package-lock.json", "{}")
        self.commit()
        report = audit(self.repo)
        self.assertEqual(report["audit"]["status"], "clear")
        self.assertEqual(report["execution"]["status"], "not-run")
        self.assertEqual(report["counts"]["tracked_entries"], 3)

    def test_sensitive_filename_no_disclosure(self):
        self.write(".env", "secret fixture")
        self.write(".env.example", "placeholder")
        self.commit()
        report = audit(self.repo)
        self.assertEqual(self.codes()["possible-sensitive-filename"], 1)
        self.assertNotIn("secret fixture", json.dumps(report))
        self.assertNotIn(".env", json.dumps(report))

    def test_missing_lock(self):
        self.write("package.json", "{}")
        self.commit()
        self.assertEqual(self.codes()["node-lockfile-missing"], 1)

    def test_ancestor_lock(self):
        self.write("apps/a/package.json", '{"packageManager":"pnpm@10"}')
        self.write("pnpm-lock.yaml", "lockfileVersion: 9")
        self.commit()
        self.assertNotIn("node-lockfile-missing", self.codes())

    def test_conflicting_lock(self):
        self.write("package.json", "{}")
        self.write("package-lock.json", "{}")
        self.write("yarn.lock", "")
        self.commit()
        self.assertIn("node-lockfile-conflict", self.codes())

    def test_manager_mismatch(self):
        self.write("package.json", '{"packageManager":"pnpm@10"}')
        self.write("package-lock.json", "{}")
        self.commit()
        self.assertIn("node-manager-mismatch", self.codes())

    def test_unreadable_manifest(self):
        self.write("package.json", '{"x":1,"x":2}')
        self.commit()
        self.assertIn("manifest-unreadable", self.codes())

    def test_strict_manifest_types_and_limits(self):
        self.write("apps/1/package.json", '{"x":NaN}')
        self.write("apps/2/package.json", '{"packageManager":null}')
        self.write("apps/3/package.json", "{}" + " " * (512 * 1024))
        self.commit()
        codes = self.codes()
        self.assertEqual(codes["manifest-unreadable"], 2)
        self.assertEqual(codes["node-manager-unsupported"], 1)

    def test_audit_batches_manifest_reads(self):
        for i in range(18):
            self.write(f"packages/lib-{i}/package.json", "{}")
        self.write("package-lock.json", "{}")
        self.write(".gitattributes", "*.png filter=lfs")
        self.commit()
        with patch("tools.git_source.subprocess.Popen", wraps=subprocess.Popen) as calls:
            report = audit(self.repo)
        self.assertEqual(report["counts"]["node_manifests"], 18)
        self.assertEqual(report["audit"]["status"], "clear")
        self.assertEqual(sum("cat-file" in c.args[0] for c in calls.call_args_list), 1)
        self.assertLessEqual(calls.call_count, 4)
        with self.assertRaises(ValueError):
            audit(self.repo / "packages")

    def test_legacy_report_does_not_replace_a_file(self):
        self.write("README.md", "fixture")
        self.commit()
        script = Path(__file__).resolve().parents[1] / "tools" / "audit.py"
        report = self.repo / "private-report.json"
        args = [
            sys.executable,
            "-I",
            str(script),
            "--repo",
            str(self.repo),
            "--output",
            str(report),
        ]
        subprocess.run(args, check=True, capture_output=True)
        first = json.loads(report.read_bytes())
        self.assertEqual(first["audit"]["status"], "clear")
        report.write_bytes(b"keep this")
        second = subprocess.run(args, capture_output=True)
        self.assertEqual(second.returncode, 1)
        self.assertEqual(report.read_bytes(), b"keep this")
        self.assertNotIn(str(report).encode(), second.stderr)

    def test_committed_only(self):
        self.write("package.json", "{}")
        self.commit()
        self.write("package-lock.json", "{}")
        self.assertIn("node-lockfile-missing", self.codes())

    def test_lfs_configuration(self):
        self.write(".gitattributes", "*.bin filter=lfs diff=lfs")
        self.commit()
        self.assertIn("lfs-configuration-present", self.codes())

    def test_symlink(self):
        self.write("target", "nonexistent")
        self.commit()
        obj = subprocess.check_output(
            ["git", "-C", str(self.repo), "rev-parse", "HEAD:target"], text=True
        ).strip()
        self.git("update-index", "--add", "--cacheinfo", f"120000,{obj},link")
        self.git("commit", "-qm", "link")
        self.assertIn("symlink-not-portable", self.codes())

    def test_submodule(self):
        self.write("README.md", "fixture")
        self.commit()
        oid = subprocess.check_output(
            ["git", "-C", str(self.repo), "rev-parse", "HEAD"], text=True
        ).strip()
        self.git("update-index", "--add", "--cacheinfo", "160000," + oid + ",vendor/lib")
        self.git("commit", "-qm", "gitlink")
        self.assertIn("submodule-external-content", self.codes())


if __name__ == "__main__":
    unittest.main()
