"""Plan an exact repair from multiple verified but incomplete snapshots.

The search space is capped at 2**8 subsets. The planner uses only content
identities. Input order, timestamps, ZIP encoding and archive names play no role.
"""

from __future__ import annotations

from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .archive import INVALID, FileSource, Member, ReadBudget, checked_bundle, require
from .inventory import Inventory, fingerprint
from .output import publish_bundle, write_inventory
from .report import base, blocked

MAX_DONORS = 8
MAX_INPUT = 320 * 1024**2
MAX_PAYLOAD = 300 * 1024**2


def inventory_bundle(bundle, *, output=None) -> dict:
    """Record the retained files of a known-good bundle. Store the ID separately."""
    report = base("lifeboat.record.v1")
    stage = "verify-source"
    try:
        with checked_bundle(Path(bundle)) as source:
            target = Inventory.from_bundle(source)
        if output is not None:
            stage = "write-inventory"
            write_inventory(Path(output), target)
        return {
            **report,
            **target.summary(),
            "status": "recorded" if output is not None else "read",
        }
    except INVALID as exc:
        return blocked(report, stage, exc)


@dataclass(frozen=True)
class Choice:
    target: Member
    source: str | None
    member: Member | None
    state: str

    def row(self):
        return [self.target.path, self.source, self.member.path if self.member else None]


@dataclass(frozen=True)
class Plan:
    summary: dict
    choices: tuple[Choice, ...]

    def report(self, details=False):
        result = dict(self.summary)
        if details:
            result["mapping"] = [
                dict(zip(("target", "source", "path"), c.row(), strict=True), state=c.state)
                for c in self.choices
            ]
        return result


def minimum_cover(masks, sizes):
    """Cover every available target. Minimize count, bytes, then sorted source IDs."""
    required = set(masks) - {0}
    best = None
    for bits in range(1 << len(sizes)):
        if best is not None and bits.bit_count() > best[0]:
            continue
        if all(bits & mask for mask in required):
            indices = tuple(i for i in range(len(sizes)) if bits & (1 << i))
            candidate = (len(indices), sum(sizes[i] for i in indices), indices)
            if best is None or candidate < best:
                best = candidate
    if best is None:
        raise ValueError("no source selection")
    return best[2]


@dataclass(frozen=True)
class Catalog:
    """Only independently matched source rows. Empty is a valid salvage result."""

    files: tuple[Member, ...]

    @property
    def files_id(self):
        return fingerprint(["lifeboat.files.v1", [[f.path, f.size, f.digest] for f in self.files]])


def solve(target: Inventory, donors: list[Inventory] | list[Catalog], *, observed=()) -> Plan:
    require(1 <= len(donors) <= MAX_DONORS, "invalid source count")
    unique = {inv.files_id: inv.files for inv in donors}
    ids = sorted(unique)
    indices = []
    masks = Counter()
    paths = set(observed)
    sizes = []
    for i, key in enumerate(ids):
        by_path, by_content = {}, {}
        size = 0
        for f in unique[key]:
            masks[f.key] |= 1 << i
            by_content.setdefault(f.key, f)
            by_path[f.path] = f
            size += f.size
        paths.update(by_path)
        sizes.append(size)
        indices.append((by_path, by_content))

    coverage = Counter(masks[f.key] for f in target.files)
    selected = minimum_cover(coverage, sizes)
    choices = []
    counts = {"same_path": 0, "remapped": 0, "different": 0, "missing": 0}
    available_bytes = 0
    for f in target.files:
        options = [i for i in selected if masks[f.key] & (1 << i)]
        if options:
            same = next((i for i in options if indices[i][0].get(f.path) == f), None)
            chosen = options[0] if same is None else same
            member = indices[chosen][1][f.key] if same is None else f
            state = "remapped" if same is None else "same_path"
            choices.append(Choice(f, ids[chosen], member, state))
            available_bytes += f.size
        else:
            state = "different" if f.path in paths else "missing"
            choices.append(Choice(f, None, None, state))
        counts[state] += 1

    sources = [
        {
            "files_id": key,
            "files": len(unique[key]),
            "bytes": sizes[i],
            "selected": i in selected,
            "exclusive": coverage[1 << i],
            "matches_inventory_files": unique[key] == target.files,
        }
        for i, key in enumerate(ids)
    ]
    complete = coverage[0] == 0
    pin = target.pin
    summary = {
        **base("lifeboat.rescue.v1"),
        "status": "ready" if complete else "incomplete",
        "target": target.summary(),
        "plan_id": fingerprint(["lifeboat.plan.v1", pin, ids, [c.row() for c in choices]]),
        "sources": sources,
        "inputs": len(donors),
        "minimum_sources_for_available": len(selected),
        "survives_any_one_source_loss": complete and not any(s["exclusive"] for s in sources),
        "counts": counts,
        "available_files": len(choices) - coverage[0],
        "available_bytes": available_bytes,
    }
    return Plan(summary, tuple(choices))


def publish_plan(output: Path, target: Inventory, plan: Plan, verified: dict[str, FileSource]):
    by_path = {c.target.path: c for c in plan.choices}

    def copy(member, sink):
        choice = by_path[member.path]
        if choice.member is None or choice.source is None or choice.member.key != member.key:
            raise ValueError("invalid source")
        verified[choice.source].copy(choice.member, sink)

    publish_bundle(output, target, copy)


@contextmanager
def open_donors(bundles, *, limit=MAX_DONORS):
    """Keep the verified handles open until the last output copy is checked."""
    require(
        isinstance(bundles, (tuple, list)) and 1 <= len(bundles) <= limit, "invalid source count"
    )
    donors, verified = [], {}
    with ExitStack() as stack:
        budget = ReadBudget(MAX_INPUT, MAX_PAYLOAD)
        for path in bundles:
            source = stack.enter_context(checked_bundle(Path(path), budget=budget))
            inventory = Inventory.from_bundle(source)
            verified.setdefault(inventory.files_id, source)
            donors.append(inventory)
        yield donors, verified, budget


def rescue(inventory, bundles, *, expect=None, output=None, details=False) -> dict:
    """Plan without writing by default. Output needs an independently kept inventory ID."""
    report = base("lifeboat.rescue.v1")
    stage = "read-inventory"
    try:
        target = Inventory.read(Path(inventory))
        if expect is None and output is not None:
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-required"}
        if expect is not None and expect != target.pin:
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
        stage = "verify-sources"
        with open_donors(bundles) as (donors, verified, _):
            stage = "plan"
            plan = solve(target, donors)
            report = plan.report(details)
            report["pin_checked"] = expect is not None
            if output is not None and report["status"] == "ready":
                stage = "write-bundle"
                publish_plan(Path(output), target, plan, verified)
                report.update(status="recovered", readback="passed")
            return report
    except INVALID as exc:
        return blocked(report, stage, exc)
