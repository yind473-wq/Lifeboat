"""Explicit, pinned file-by-file salvage from damaged backups or ordinary ZIPs.

This does NOT relax normal bundle verification. The ZIP envelope must be
readable and safe. The manifest, if present, is not a trust anchor here.
"""

from __future__ import annotations

import zipfile
import zlib
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from .archive import (
    INVALID,
    MAX_CONTENT,
    MAX_FILES,
    MAX_META,
    FileSource,
    Member,
    ReadBudget,
    check_paths,
    checked_directory,
    hash_entry,
    require,
)
from .inventory import Inventory
from .recovery import MAX_DONORS, MAX_INPUT, MAX_PAYLOAD, Catalog, publish_plan, solve
from .report import base, blocked


def collect(archive, names, budget, wanted, totals, observed):
    """Read plausible candidates only. Keep matching *whole files*, never byte fragments."""
    wrapped = "lifeboat.json" in names and all(
        name == "lifeboat.json" or name.startswith("project/") for name in names
    )
    prefix = "project/" if wrapped else ""
    if wrapped:
        require(names["lifeboat.json"].file_size <= MAX_META, "oversized manifest")
        names = {name: info for name, info in names.items() if name != "lifeboat.json"}
    require(len(names) <= MAX_FILES, "too many files")
    check_paths(name.removeprefix(prefix) for name in names)
    payload = sum(info.file_size for info in names.values())
    require(payload <= MAX_CONTENT, "source too large")
    budget.consume(payload)
    files = []
    for name, info in names.items():
        path = name.removeprefix(prefix)
        observed.add(path)
        size = info.file_size
        if size not in wanted:
            totals["skipped_length"] += 1
            continue
        try:
            digest = hash_entry(archive, name, size)
        except (zipfile.BadZipFile, zlib.error, EOFError, ValueError):
            totals["unreadable"] += 1
            continue
        if digest not in wanted[size]:
            totals["wrong_content"] += 1
            continue
        totals["matched"] += 1
        files.append(Member(path, size, digest))
    return Catalog(tuple(sorted(files, key=lambda f: f.path))), FileSource(archive, prefix)


def salvage(inventory, archives, *, expect, output=None, details=False) -> dict:
    """Plan a rescue from ordinary or damaged ZIP files. The external pin is mandatory."""
    report = {
        **base("lifeboat.salvage.v1"),
        "source_integrity": "not-established",
        "selection": "pinned-whole-files-only",
    }
    stage = "read-inventory"
    try:
        target = Inventory.read(Path(inventory))
        if not expect or target.pin != expect:
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
        stage = "inspect-sources"
        require(
            isinstance(archives, (list, tuple)) and 1 <= len(archives) <= MAX_DONORS,
            "invalid sources",
        )
        wanted = {}
        for member in target.files:
            wanted.setdefault(member.size, set()).add(member.digest)
        totals = Counter(matched=0, unreadable=0, wrong_content=0, skipped_length=0)
        observed, donors, handles = set(), [], {}
        with ExitStack() as stack:
            budget = ReadBudget(MAX_INPUT, MAX_PAYLOAD)
            for path in archives:
                archive, names = stack.enter_context(
                    checked_directory(Path(path), budget, allow_directories=True)
                )
                donor, source = collect(archive, names, budget, wanted, totals, observed)
                handles.setdefault(donor.files_id, source)
                donors.append(donor)
            stage = "plan"
            plan = solve(target, donors, observed=observed)
            report = {
                **plan.report(details),
                **report,
                "entries": dict(totals),
                "pin_checked": True,
            }
            if output is not None and report["status"] == "ready":
                stage = "write-bundle"
                publish_plan(Path(output), target, plan, handles)
                report.update(status="recovered", readback="passed")
            return report
    except INVALID as exc:
        return blocked(report, stage, exc)
