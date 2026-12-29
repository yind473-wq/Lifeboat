"""True Git object reads and real ZIP restore, including damaged and dirty trees."""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from test_archive import write_bundle

from tools import (
    drill_repository,
    inventory_bundle,
    inventory_repository,
    rescue,
    snapshot_repository,
)
from tools.archive import CHUNK
from tools.capture import Capture
from tools.cli import main
from tools.git_source import Batch, Entry, git


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "committed"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Fixture")
        self.git("config", "core.autocrlf", "false")
        self.bundle = self.root / "out.lifeboat"
        self.inv = self.root / "ref.json"
        self.spec = self.root / "policy.json"

    def git(self, *args):
        return (
            subprocess.check_output(["git", "-C", str(self.repo), *args], stderr=subprocess.DEVNULL)
            .strip()
            .decode()
        )

    def commit(self, files):
        for path, data in files.items():
            p = self.repo / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        self.git("add", "-f", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = main(list(map(str, args)))
        return status, json.loads(out.getvalue())

    def contract(self, targets, edges):
        self.spec.write_text(
            json.dumps({"schema": "lifeboat.contract.v1", "entrypoints": targets, "edges": edges}),
            encoding="utf-8",
        )
        return self.spec

    def test_cli_can_pin_requirements_without_freezing_a_whole_commit(self):
        self.commit({"main": b"1", "dep": b"v1"})
        flags = ["drill", "--repo", self.repo]
        spec = self.contract(["main"], [["main", "dep"]])
        pin = self.cli(*flags, "--contract", spec)[1]["contract"]["contract_id"]
        flags.extend(["--expect-contract", pin])
        self.assertEqual(self.cli(*flags)[1]["code"], "contract-pin-mismatch")
        self.commit({"dep": b"v2"})
        flags.extend(["--contract", spec])
        code, result = self.cli(*flags)
        self.assertEqual((code, result["contract_pin_checked"]), (0, True))
        self.contract(["main"], [])
        code, result = self.cli(*flags)
        self.assertEqual(
            (code, result["stage"], result["code"]), (1, "trust", "contract-pin-mismatch")
        )
        self.assertNotIn("commit", result)

    def test_git_roundtrip_ignores_filters_untracked_index_and_uncommitted(self):
        files = {
            "a.txt": b"original\r\n",
            "docs/文本.md": b"doc",
            "empty": b"",
            "node.js": b"\0\xff",
            ".gitattributes": b"a.txt -text export-ignore filter=notused\n",
        }
        oid = self.commit(files)
        self.git("config", "filter.notused.smudge", "exit 99")
        (self.repo / "a.txt").write_bytes(b"changed")
        self.git("add", "a.txt")
        (self.repo / "untracked").write_bytes(b"not referenced")
        (self.repo / "node.js").unlink()
        with patch.dict(
            os.environ, {"GIT_DIR": str(self.root / "bogus"), "GIT_WORK_TREE": str(self.root)}
        ):
            code, record = self.cli("inventory", "--repo", self.repo, "--output", self.inv)
            self.assertEqual((code, record["commit"]), (0, oid))
        pin = record["inventory_id"]
        cmd = ["snapshot", "--repo", self.repo, "--output", self.bundle, "--expect"]
        self.assertEqual(self.cli(*cmd, "0" * 64)[1]["code"], "pin-mismatch")
        self.assertFalse(self.bundle.exists())
        code, saved = self.cli(*cmd, pin)
        self.assertEqual((code, saved["status"]), (0, "saved"))
        self.assertEqual(inventory_bundle(self.bundle)["inventory_id"], pin)
        self.assertEqual(
            rescue(self.inv, [self.bundle], expect=pin)["counts"]["same_path"], len(files)
        )
        another = self.root / "second.lifeboat"
        self.assertEqual(snapshot_repository(self.repo, output=another)["status"], "saved")
        self.assertEqual(another.read_bytes(), self.bundle.read_bytes())
        with zipfile.ZipFile(self.bundle) as z:
            for name, expected in files.items():
                self.assertEqual(z.read("project/" + name), expected)
        for extra in ([], ["--against", self.bundle]):
            status, result = self.cli("drill", "--repo", self.repo, "--fail-on-omissions", *extra)
            self.assertEqual((status, result["comparison"]["exact"]), (0, len(files)))
            self.assertEqual(result["project_zip_readback"], "passed")
            self.assertEqual(result["execution"], "not-run")

    def test_ref_change_between_read_and_publication(self):
        self.commit({"file": b"first"})
        pinned = Capture.read(self.repo)
        self.commit({"file": b"second"})
        pinned.publish(self.bundle)
        with zipfile.ZipFile(self.bundle) as z:
            self.assertEqual(z.read("project/file"), b"first")
        self.assertEqual(drill_repository(self.repo, against=self.bundle)["status"], "incomplete")

    def test_excluded_inputs_and_strict_gate(self):
        secret = b"password=" + b"x" * 22
        files = {
            "index.html": b"x",
            ".env": b"hidden",
            "data.bin": b"n" * (CHUNK - 4) + secret,
            "foo/node_modules/x": b"x",
            "secrets.json": b"{}",
            ".env.sample": b"sample",
            "model.pkl": b"version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 30\n",
        }
        oid = self.commit(files)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{oid},package/lib")
        link = self.git("hash-object", "-w", "--", "index.html")
        self.git("update-index", "--add", "--cacheinfo", f"120000,{link},shortcut")
        self.git("commit", "-qm", "gitlink and symlink")
        r = drill_repository(self.repo)
        self.assertEqual((r["files"], r["omitted"]), (2, 7))
        self.assertEqual(
            r["exclusions"],
            {
                "sensitive-name": 2,
                "symlink": 1,
                "sensitive-content": 1,
                "lfs-pointer": 1,
                "dependency-directory": 1,
                "submodule": 1,
            },
        )
        self.assertNotIn("data.bin", json.dumps(r))
        self.assertEqual(r["status"], "passed")
        self.assertEqual(
            drill_repository(self.repo, fail_on_omissions=True)["status"], "incomplete"
        )
        r = drill_repository(
            self.repo,
            contract=self.contract(["index.html"], [["index.html", "data.bin"]]),
            details=True,
        )
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["project_zip_readback"], "passed")
        self.assertEqual(r["contract"]["affected_entrypoints"], 1)
        snapshot_repository(self.repo, output=self.bundle)
        self.assertNotIn(secret, self.bundle.read_bytes())
        self.assertNotIn(b"hidden", self.bundle.read_bytes())

    def test_empty_invalid_subdirectory_and_all_omitted_fail_closed(self):
        self.assertEqual(inventory_repository(self.repo)["status"], "blocked")
        self.commit({".env": b"secret"})
        self.assertEqual(snapshot_repository(self.repo, output=self.bundle)["status"], "blocked")
        self.assertFalse(self.bundle.exists())
        self.commit({"src/test": b"ok"})
        self.assertEqual(drill_repository(self.repo / "src")["status"], "blocked")
        self.spec.write_text('{"run":"do not execute"}')
        self.assertEqual(drill_repository(self.repo, contract=self.spec)["stage"], "read-contract")
        with self.assertRaises(ValueError):
            git(self.repo, "rev-parse", "HEAD", limit=1)

    def test_detects_valid_but_wrong_snapshot_and_transitive_breaks(self):
        self.commit({"cli": b"1", "ui": b"2", "shared": b"3", "leaf": b"4", "missing": b"5"})
        write_bundle(
            self.bundle, {"cli": b"1", "ui": b"2", "shared": b"3", "leaf": b"old", "extra": b""}
        )
        spec = self.contract(
            ["cli", "ui"], [["cli", "shared"], ["ui", "shared"], ["shared", "leaf"]]
        )
        r = drill_repository(self.repo, against=self.bundle, contract=spec)
        self.assertNotIn("leaf", json.dumps(r))
        self.assertEqual((r["status"], r["project_zip_readback"]), ("incomplete", "not-run"))
        self.assertEqual(
            [r["comparison"][k] for k in ("different", "missing", "extra", "exact")], [1, 1, 1, 3]
        )
        self.assertEqual(r["contract"]["affected_entrypoints"], 2)
        r = drill_repository(self.repo, against=self.bundle, contract=spec, details=True)
        self.assertEqual(r["contract"]["witnesses"][0]["chain"], ["cli", "shared", "leaf"])
        self.assertEqual(r["comparison"]["paths"]["missing"], ["missing"])

    def test_damaged_offline_object_never_publishes(self):
        self.commit({"lost": b"lost content"})
        obj = self.git("rev-parse", "HEAD:lost")
        # Only damage the synthetic, disposable fixture.
        missing = self.repo / ".git" / "objects" / obj[:2] / obj[2:]
        missing.chmod(0o600)
        missing.unlink()
        self.assertEqual(snapshot_repository(self.repo, output=self.bundle)["status"], "blocked")
        self.assertFalse(self.bundle.exists())

    def test_corrupt_batch_streams_and_unavailable_executable(self):
        oid = "0" * 40
        header = (oid + " blob 4\n").encode()
        for data in (b"", header + b"x", header + b"data\n", b"wrong\n", header + b"data"):
            with self.assertRaises(ValueError):
                list(Batch(io.BytesIO(data)).chunks(Entry("x", "100644", oid, 4)))
        with patch("tools.git_source.subprocess.Popen", side_effect=FileNotFoundError):
            report = inventory_repository(self.repo)
        self.assertEqual((report["status"], report["stage"]), ("blocked", "read-repository"))

    def test_no_tmp_leak_on_io_failure(self):
        self.commit({"first": b"1"})
        with (
            patch("tools.drill.verify_project_zip", side_effect=PermissionError),
            patch("tempfile.tempdir", str(self.root)),
        ):
            r = drill_repository(self.repo)
        self.assertEqual((r["status"], r["code"]), ("blocked", "permission-denied"))
        self.assertFalse(list(self.root.glob("lifeboat-drill-*")))
