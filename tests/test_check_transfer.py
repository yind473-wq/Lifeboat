"""Exercise the source checkout's transfer checker from an unrelated directory."""

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

from scripts.check_transfer import BUNDLE_LIMIT, MAX_TRANSFER, recovery_hint

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_transfer.py"


def archive(entries, *, compression=zipfile.ZIP_STORED, comment=b""):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as z:
        z.comment = comment
        for name, data in entries:
            z.writestr(name, data)
    return output.getvalue()


def transfer_entries(*, wrong_digest=False, changed_payload=False, payload=b"first", omitted=()):
    manifest = {"schema": "lifeboat.bundle.v1", "files": [], "omitted": omitted}
    entries = []
    if payload is not None:
        member = {
            "path": "private-source.txt",
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
        manifest["files"].append(member)
        entries.append(("project/" + member["path"], b"other" if changed_payload else payload))
    # Rebind the exact inner archive even when the file no longer matches its manifest.
    inner = archive([("lifeboat.json", json.dumps(manifest)), *entries])
    fields = ("goal", "decisions", "completed", "pending", "checks")
    record = {
        "schema": "lifeboat.handoff.v1",
        "createdAt": "2026-12-22T00:00:00Z",
        "bundle": {
            "name": "project.lifeboat",
            "bytes": len(inner),
            "sha256": "0" * 64 if wrong_digest else hashlib.sha256(inner).hexdigest(),
        },
        "context": {**dict.fromkeys(fields, ""), "goal": "private-goal"},
        "frameworks": [],
        "verification": {"integrity": "not-independently-verified", "execution": "not-run"},
        "authenticity": "not-established",
    }
    return [
        ("project.lifeboat", inner),
        ("handoff.json", json.dumps(record)),
        ("HANDOFF.md", b"private-markdown"),
    ]


class CheckTransferTests(unittest.TestCase):
    def check_report(
        self,
        data,
        archive_status,
        binding="not-run",
        integrity="not-run",
        *,
        suffix=".zip",
        counts=(1, 0),
    ):
        with tempfile.TemporaryDirectory(prefix="private-work-") as temp:
            work = Path(temp).resolve()
            source = work / ("private-renamed" + suffix)
            source.write_bytes(data)
            for name in ("project.lifeboat", "handoff.json", "HANDOFF.md"):
                (work / name).write_bytes(b"keep this file")
            before = {p.name: p.read_bytes() for p in work.iterdir()}
            result = subprocess.run(
                [sys.executable, "-I", str(SCRIPT), str(source)],
                cwd=work,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(set(before), {p.name for p in work.iterdir()})
            for name, content in before.items():
                self.assertEqual((work / name).read_bytes(), content)
        expected = (archive_status, binding, integrity)
        self.assertEqual(result.returncode, 0 if expected == ("passed",) * 3 else 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertNotIn("private-", json.dumps(report) + result.stderr)
        self.assertEqual((report["archive"], report["binding"], report["integrity"]), expected)
        self.assertEqual(report["execution"], "not-run")
        self.assertEqual(report["authenticity"], "not-established")
        if integrity == "passed":
            self.assertEqual((report["files"], report["omitted"]), counts)
        else:
            self.assertNotIn("files", report)
            self.assertNotIn("omitted", report)
        self.assertIsInstance(report["next_step"], str)
        self.assertTrue(report["next_step"].strip())
        return report["next_step"]

    def test_renamed_transfer(self):
        self.check_report(archive(transfer_entries()), "passed", "passed", "passed")

    def test_no_files_is_distinct_from_one_zero_byte_file(self):
        omitted = [{"path": "private-missing.txt", "bytes": 5, "reason": "excluded"}]
        for payload, count in ((None, 0), (b"", 1)):
            with self.subTest(count=count):
                data = archive(transfer_entries(payload=payload, omitted=omitted))
                hint = self.check_report(
                    data, "passed", "passed", "passed", suffix=".bin", counts=(count, 1)
                )
                if count:
                    self.assertIn("Add .zip", hint)
                else:
                    self.assertIn("no project files", hint)
                    self.assertIn("another backup", hint)
                    self.assertNotIn("Add .zip", hint)

    def test_deflated_transfer(self):
        data = archive(transfer_entries(), compression=zipfile.ZIP_DEFLATED)
        self.check_report(data, "passed", "passed", "passed")

    def test_inconsistent_local_header_stops_before_recovery(self):
        # Only the first local header changes. The directory and payload still agree.
        for offset in (14, 18, 22):  # CRC, compressed size, original size
            with self.subTest(offset=offset):
                data = bytearray(archive(transfer_entries()))
                data[offset] ^= 1
                hint = self.check_report(data, "failed", suffix=".bin")
                self.assertNotIn("Add .zip", hint)

    def test_zip_comment_is_outside_the_transfer_format(self):
        self.check_report(archive(transfer_entries(), comment=b"private-note"), "failed")

    def test_transfer_with_wrong_extension(self):
        data = archive(transfer_entries())
        for suffix in ("", ".bin", ".lifeboat"):
            with self.subTest(suffix=suffix):
                hint = self.check_report(data, "passed", "passed", "passed", suffix=suffix)
                self.assertIn(".zip", hint)
                self.assertIn("copy", hint)

    def test_renaming_and_browser_limit_are_independent(self):
        renamed = Path("private-download.bin")
        exact = recovery_hint(renamed, BUNDLE_LIMIT)
        self.assertIn(".zip", exact)
        self.assertIn("Select only the ZIP", exact)
        self.assertNotIn("exceeds", exact)

        large = recovery_hint(renamed, BUNDLE_LIMIT + 1)
        self.assertLess(large.index(".zip"), large.index("Select only the ZIP"))
        self.assertIn("project.lifeboat", large)
        self.assertIn("81 MiB", large)
        self.assertIn("v1.0.0", large)
        self.assertNotIn("private-", large)

        upper = recovery_hint(Path("private-archive.ZIP"), MAX_TRANSFER)
        self.assertNotIn("Add .zip", upper)
        self.assertIn("Select only the ZIP", upper)
        self.assertIn("81 MiB", upper)

    def test_wrong_sidecar_digest_stops_before_integrity_check(self):
        self.check_report(archive(transfer_entries(wrong_digest=True)), "passed", "failed")

    def test_bound_bundle_with_changed_payload(self):
        self.check_report(
            archive(transfer_entries(changed_payload=True)), "passed", "passed", "failed"
        )

    def test_unexpected_missing_or_duplicate_members(self):
        entries = transfer_entries()
        self.check_report(archive([*entries, ("private-extra.txt", b"x")]), "failed")
        self.check_report(archive(entries[:-1]), "failed")
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
            duplicate = archive([*entries, entries[1]])
        self.check_report(duplicate, "failed")

    def test_oversized_or_misnamed_notes(self):
        entries = transfer_entries()
        self.check_report(
            archive([*entries[:-1], ("HANDOFF.md", b"x" * (256 * 1024 + 1))]), "failed"
        )
        self.check_report(archive([*entries[:-1], ("other.txt", b"private-markdown")]), "failed")

    def test_unreadable_or_corrupt_archive(self):
        self.check_report(b"not a ZIP", "failed")
        data = archive(transfer_entries())
        # Keep valid JSON and the same length, leaving the outer ZIP's CRC stale.
        self.check_report(data.replace(b"private-goal", b"private-edit"), "failed")
