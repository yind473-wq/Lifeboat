"""Prevent the next single-source loss using one additional whole-file reserve.

For each target byte string present in only one distinct source file set, a
new reserve MUST hold it once. Reusing identical bytes for multiple target
paths attains that lower bound. This says nothing about erasure coding, the
number of storage devices, their independence, or the size of compressed ZIPs.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .archive import INVALID, Member, checked_bundle, require
from .atomic_file import new_file
from .inventory import Inventory
from .output import build_zip, stored_size
from .recovery import MAX_DONORS, Plan, open_donors, solve
from .report import base, blocked

TITLE = "Lifeboat reserve (partial, use with the original inventory)"


def exposure(plan: Plan, donors: list[Inventory]):
    """Count distinct inventories, never repeated paths or archive copies."""
    distinct = {d.files_id: d for d in donors}
    coverage = Counter(key for d in distinct.values() for key in {f.key for f in d.files})
    return [c for c in plan.choices if coverage[c.target.key] == 1]


def reserve_inventory(exposed, donors):
    # Synthetic filenames keep the original paths private and make it clear
    # that this is a pool of objects rather than a project to unpack and run.
    wanted = {c.target.key: c for c in exposed}
    names = {f.path.split("/", 1)[0] for d in donors for f in d.files}
    prefix = next(
        f"lifeboat-reserve-{i}"
        for i in range(len(names) + 1)
        if f"lifeboat-reserve-{i}" not in names
    )
    files = [Member(f"{prefix}/{i:04d}.bin", *key) for i, key in enumerate(sorted(wanted))]
    # This private file may contain any of the original project data.
    return Inventory.create(files, private=True), wanted


def check_losses(target, donors, extra):
    """Replan once without each distinct logical copy, including the reserve."""
    sources = {d.files_id: d for d in donors}
    require(extra.files_id not in sources, "reserve collides with an input")
    sources[extra.files_id] = extra
    for lost in sources:
        left = [d for key, d in sources.items() if key != lost]
        require(solve(target, left).summary["status"] == "ready", "loss rehearsal failed")
    return len(sources)


def reserve(inventory, bundles, *, expect, output=None, details=False) -> dict:
    """Plan or save a minimal private reserve. Keep it in a separate failure domain."""
    report = {
        **base("lifeboat.reserve.v1"),
        "model": "loss-of-one-distinct-file-set",
        "storage_independence": "not-established",
    }
    stage = "read-inventory"
    try:
        target = Inventory.read(Path(inventory))
        if not expect or expect != target.pin:
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
        stage = "verify-sources"
        with open_donors(bundles, limit=MAX_DONORS - 1) as (donors, handles, budget):
            stage = "plan"
            plan = solve(target, donors)
            report.update(
                inventory_id=target.pin,
                plan_id=plan.summary["plan_id"],
                target_bytes=plan.summary["target"]["bytes"],
                distinct_sources=len(handles),
                unavailable_files=len(target.files) - plan.summary["available_files"],
            )
            if report["unavailable_files"]:
                return {**report, "status": "incomplete"}
            exposed = exposure(plan, donors)
            report["exposed_files"] = len(exposed)
            if not exposed:
                return {**report, "status": "already-covered"}
            extra, wanted = reserve_inventory(exposed, donors)
            size = stored_size(extra, TITLE)
            payload = sum(f.size for f in extra.files)
            report.update(
                reserve_inventory_id=extra.pin,
                reserve_objects=len(wanted),
                reserve_bytes=payload,
                archive_bytes=size,
            )
            if details:
                report["exposed_paths"] = [c.target.path for c in exposed]
            if size > budget.compressed or payload > budget.expanded:
                return {**report, "status": "blocked", "stage": "plan", "code": "combined-limit"}
            if output is None:
                return {**report, "status": "ready"}
            stage = "write-reserve"

            def copy(member, sink):
                choice = wanted[member.key]
                require(choice.source is not None and choice.member is not None, "unknown source")
                handles[choice.source].copy(choice.member, sink)

            with new_file(Path(output)) as staged:
                build_zip(staged, extra, copy, title=TITLE)
                require(staged.stat().st_size == size, "reserve ZIP size mismatch")
                stage = "check-losses"
                with checked_bundle(staged, budget=budget) as check:
                    verified = Inventory.from_bundle(check)
                    require(verified == extra, "reserve readback mismatch")
                    trials = check_losses(target, donors, verified)
            return {
                **report,
                "status": "saved",
                "readback": "passed",
                "loss_plans_verified": trials,
            }
    except INVALID as exc:
        return blocked(report, stage, exc)
