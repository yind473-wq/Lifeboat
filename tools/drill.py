"""A real offline restore rehearsal. Compare to Git, never to the ZIP alone."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .archive import INVALID, checked_bundle
from .capture import Capture
from .contract import Contract
from .inventory import Inventory
from .output import build_zip, verify_project_zip
from .report import base, blocked


def compare(expected: Inventory, actual: Inventory, details=False):
    wanted = {f.path: f.key for f in expected.files}
    have = {f.path: f.key for f in actual.files}
    different = {p for p in wanted.keys() & have.keys() if wanted[p] != have[p]}
    exact = (wanted.keys() & have.keys()) - different
    gaps = {
        "missing": wanted.keys() - have.keys(),
        "different": different,
        "extra": have.keys() - wanted.keys(),
    }
    report = {
        "exact": len(exact),
        **{name: len(paths) for name, paths in gaps.items()},
        "same_omissions": expected.omitted == actual.omitted,
        "same_sensitive_flag": expected.private == actual.private,
        "matches": expected == actual,
    }
    if details:
        report["paths"] = {name: sorted(paths) for name, paths in gaps.items()}
    return report, exact


def drill_repository(
    repo=".",
    *,
    against=None,
    contract=None,
    expect_contract=None,
    fail_on_omissions=False,
    details=False,
) -> dict:
    """Prove a byte-for-byte round trip of retained paths, independently of execution."""
    report = {
        **base("lifeboat.drill.v1"),
        "mode": "existing" if against is not None else "roundtrip",
        "project_zip_readback": "not-run",
        "contract_pin_checked": False,
        "fail_on_omissions": bool(fail_on_omissions),
    }
    stage = "read-contract"
    try:
        requirements = Contract.read(contract) if contract is not None else None
        if expect_contract is not None:
            if requirements is None or requirements.pin != expect_contract:
                return {
                    **report,
                    "status": "blocked",
                    "stage": "trust",
                    "code": "contract-pin-mismatch",
                }
            report["contract_pin_checked"] = True
        stage = "read-repository"
        source = Capture.read(repo)
        report.update(source.summary(details))
        stage = "scratch"
        with tempfile.TemporaryDirectory(prefix="lifeboat-drill-") as scratch:
            if against is None:
                stage = "write-bundle"
                bundle = Path(scratch) / "snapshot.lifeboat"
                source.publish(bundle)
            else:
                bundle = Path(against)
            stage = "verify-bundle"
            with checked_bundle(bundle) as verified:
                actual = Inventory.from_bundle(verified)
                comparison, exact = compare(source.target, actual, details)
                report["comparison"] = comparison
                report["observed_inventory_id"] = actual.pin
                if requirements:
                    report["contract"] = requirements.evaluate(exact, details=details)
                if not comparison["matches"]:
                    return {**report, "status": "incomplete"}
                stage = "restore-project"
                restored = Path(scratch) / "project.zip"
                build_zip(restored, actual, verified.copy, bundle=False)
                stage = "check-project"
                verify_project_zip(restored, source.target)
                report["project_zip_readback"] = "passed"
        failed_policy = (fail_on_omissions and source.target.omitted) or (
            requirements and report["contract"]["status"] != "passed"
        )
        return {**report, "status": "incomplete" if failed_policy else "passed"}
    except INVALID as exc:
        return blocked(report, stage, exc)
