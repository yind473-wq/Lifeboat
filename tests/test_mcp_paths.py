import tempfile
import unittest
from pathlib import Path

from tools.mcp_server import safe_report, workspace_file


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "project.lifeboat").write_bytes(b"fixture")
        (self.root / "notes.json").write_text("{}")

    def test_regular_file(self):
        self.assertEqual(
            workspace_file(self.root, "project.lifeboat", ".lifeboat"),
            self.root / "project.lifeboat",
        )

    def test_bad_paths(self):
        for name in (
            "../x.lifeboat",
            "/tmp/x.lifeboat",
            "C:/x.lifeboat",
            "a/../project.lifeboat",
            "a//x.lifeboat",
            "a\\x.lifeboat",
            "./project.lifeboat",
            "notes.json",
            "",
        ):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                workspace_file(self.root, name, ".lifeboat")

    def link(self, name, to, *, directory=False):
        try:
            (self.root / name).symlink_to(self.root / to, target_is_directory=directory)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                self.skipTest("Windows runner lacks permission to create symlinks")
            raise

    def test_symlink(self):
        self.link("alias.lifeboat", "project.lifeboat")
        with self.assertRaises(ValueError):
            workspace_file(self.root, "alias.lifeboat", ".lifeboat")

    def test_symlink_parent(self):
        (self.root / "folder").mkdir()
        self.link("alias", "folder", directory=True)
        with self.assertRaises(ValueError):
            workspace_file(self.root, "alias/file.lifeboat", ".lifeboat")

    def test_redaction(self):
        r = {
            "integrity": {"status": "failed", "reason": "private/path"},
            "execution": {"status": "not-run"},
            "reason": "private/path",
        }
        self.assertNotIn("private/path", str(safe_report(r)))
        self.assertIn("private/path", str(r))


if __name__ == "__main__":
    unittest.main()
