import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from test_archive import write_bundle

from tools import inventory_bundle, replay_recovery, rescue, salvage
from tools.cli import main


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.inv = self.work / "inventory"
        self.receipt = self.work / "receipt"
        self.full = write_bundle(self.work / "full", {"a": b"1", "b": b"2"})
        self.donors = [write_bundle(self.work / k, {k + ".txt": k.encode()}) for k in ("1", "2")]
        self.expect = inventory_bundle(self.full, output=self.inv)["inventory_id"]
        self.output = self.work / "new.lifeboat"

    def trial(self, record, result=None):
        self.receipt.write_text(json.dumps(record), encoding="utf-8")
        return replay_recovery(
            self.receipt, self.inv, self.donors, expect=self.expect, result=result or self.output
        )

    def test_reports_can_be_recomputed_without_publishing(self):
        for method in rescue, salvage:
            for details in False, True:
                record = method(
                    self.inv, self.donors, output=self.output, expect=self.expect, details=details
                )
                raw = self.output.read_bytes()
                self.assertEqual(self.trial(record)["status"], "passed")
                text = io.StringIO()
                with contextlib.redirect_stdout(text):
                    code = main(
                        [
                            "replay",
                            str(self.inv),
                            *map(str, self.donors[::-1]),
                            "--expect",
                            self.expect,
                            "--receipt",
                            str(self.receipt),
                            "--result",
                            str(self.output),
                        ]
                    )
                self.assertEqual((code, json.loads(text.getvalue())["status"]), (0, "passed"))
                self.assertEqual(self.output.read_bytes(), raw)
                self.output.unlink()

    def test_reject_claims_and_changed_sources_even_when_result_is_intact(self):
        r = rescue(self.inv, self.donors, output=self.output, expect=self.expect)
        for wrong in (
            dict(r, pin_checked=1),
            dict(r, execution="passed"),
            dict(r, plan_id="f" * 64),
            dict(r, extra="spoofed"),
        ):
            self.assertEqual(self.trial(wrong)["status"], "mismatch")
        self.assertEqual(self.trial(r, self.donors[0])["result"], "different")
        self.assertEqual(self.trial(r, self.work / "missing")["code"], "invalid-result")
        write_bundle(self.donors[0], {"changed": b"1"})
        self.assertEqual(self.trial(r)["plan"], "different")
        self.donors.pop()
        self.assertEqual(self.trial(r)["code"], "cannot-reproduce")

    def test_invalid_claims_have_no_effect(self):
        for record in (
            [],
            {},
            None,
            {"schema": []},
            {"schema": "other", "status": "recovered"},
            rescue(self.inv, self.donors),
        ):
            self.assertEqual(self.trial(record)["status"], "blocked")
        self.assertFalse(self.output.exists())
