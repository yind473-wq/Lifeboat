"""Replay an aggregate or detailed recovery receipt without writing any files."""

import json
from pathlib import Path

from .archive import INVALID, MAX_META, parse_json, read_small, require
from .recovery import inventory_bundle, rescue
from .report import base, blocked
from .salvage_zip import salvage

METHODS = {"lifeboat.rescue.v1": rescue, "lifeboat.salvage.v1": salvage}


def normalized(value):
    # Insist on the exact types, e.g. 1 and true must remain distinguishable.
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def replay_recovery(receipt, inventory, sources, *, expect, result):
    """Recheck a completed claim against actual sources and the actual output.

    A match says the claimed result is reproducible. It does not establish who
    performed the original operation, when, or with what machine or software.
    """
    report = {
        **base("lifeboat.replay.v1"),
        "plan": "not-run",
        "result": "not-run",
    }
    stage = "receipt"
    try:
        claim = parse_json(read_small(Path(receipt), 3 * MAX_META))
        require(
            isinstance(claim, dict)
            and isinstance(claim.get("schema"), str)
            and claim["schema"] in METHODS
            and claim.get("status") == "recovered"
            and isinstance(expect, str)
            and expect,
            "expected a completed recovery claim and external pin",
        )
        stage = "recompute"
        planned = METHODS[claim["schema"]](
            inventory, sources, expect=expect, details="mapping" in claim
        )
        if planned["status"] != "ready":
            return {**report, "status": "blocked", "stage": stage, "code": "cannot-reproduce"}
        # The dry run has no output. Compare that final assertion separately below.
        recomputed = {**planned, "status": "recovered", "readback": "passed"}
        if normalized(claim) != normalized(recomputed):
            return {**report, "status": "mismatch", "plan": "different"}
        report.update(plan="matched", plan_id=planned["plan_id"], inventory_id=expect)
        stage = "verify-result"
        observed = inventory_bundle(result)
        if observed["status"] != "read":
            return {**report, "status": "blocked", "stage": stage, "code": "invalid-result"}
        if observed["inventory_id"] != expect:
            return {**report, "status": "mismatch", "result": "different"}
        return {**report, "status": "passed", "result": "matched"}
    except INVALID as exc:
        return blocked(report, stage, exc)
