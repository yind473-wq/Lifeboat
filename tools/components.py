"""Assessment of declared components, with explicit derivation of a narrower reference.

Never silently weaken full-project recovery. A selected component receives a
new inventory. All out-of-scope paths remain visible as omissions. The old
inventory and its ID continue to describe the whole retained project.
"""

from pathlib import Path

from .archive import INVALID
from .contract import Contract
from .inventory import Inventory, Omission, fingerprint
from .output import write_inventory
from .recovery import rescue
from .report import base, blocked
from .salvage_zip import salvage


def scoped_inventory(parent: Inventory, selected: Contract) -> Inventory:
    scope = selected.required
    keep, omit = [], list(parent.omitted)
    for item in parent.files:
        if item.path in scope:
            keep.append(item)
        else:
            omit.append(Omission(item.path, item.size, "outside-selected-scope"))
    if len(keep) != len(scope):
        raise ValueError("unavailable path in selected scope")
    return Inventory.create(keep, omit, parent.private)


def triage(
    inventory,
    sources,
    *,
    contract,
    expect=None,
    expect_contract=None,
    entries=None,
    save_scope=None,
    allow_salvage=False,
    details=False,
):
    """Assess exact coverage for the required paths of each declared entrypoint.

    Scope export requires both independent IDs, explicit selection, and all
    transitive dependencies. No project files are copied by this function.
    """
    report = {
        **base("lifeboat.triage.v1"),
        "scope": "declared-paths-only",
        "mode": "salvage" if allow_salvage else "strict",
    }
    stage = "read-inventory"
    try:
        target = Inventory.read(Path(inventory))
        stage = "read-contract"
        graph = Contract.read(contract)
        parent_id, contract_id = target.pin, graph.pin
        if save_scope is not None and (not expect or not expect_contract or not entries):
            return {
                **report,
                "status": "blocked",
                "stage": "trust",
                "code": "selection-and-pins-required",
            }
        if allow_salvage and not expect:
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-required"}
        if (expect is not None and expect != parent_id) or (
            expect_contract is not None and expect_contract != contract_id
        ):
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
        stage = "select-entrypoints"
        selected = graph if entries is None else graph.selected(entries)
        stage = "inspect-sources"
        method = salvage if allow_salvage else rescue
        # The internal check prevents mixing two revisions of an unpinned
        # reference during a dry run. Only caller-provided pins count as trust.
        coverage = method(inventory, sources, expect=parent_id, details=True)
        if coverage["status"] == "blocked":
            return {**report, "status": "blocked", "stage": stage, "code": coverage["code"]}
        present = {row["target"] for row in coverage["mapping"] if row["source"] is not None}
        assessment = selected.evaluate(present, details=details)
        report.update(
            inventory_id=parent_id,
            contract_id=contract_id,
            inventory_pin_checked=expect is not None,
            contract_pin_checked=expect_contract is not None,
            project_status=coverage["status"],
            project_files=len(target.files),
            project_available=len(present),
            plan_id=coverage["plan_id"],
            assessment=assessment,
        )
        if allow_salvage:
            report["source_integrity"] = "not-established"
        if assessment["status"] != "passed":
            return {**report, "status": "incomplete"}
        if entries is not None:
            stage = "derive-scope"
            reference = scoped_inventory(target, selected)
            report.update(
                scope_inventory_id=reference.pin,
                scope_files=len(reference.files),
                outside_scope=len(target.files) - len(reference.files),
                derivation_id=fingerprint(
                    ["lifeboat.scope.v1", parent_id, contract_id, selected.roots, reference.pin]
                ),
            )
            if save_scope is not None:
                stage = "write-scope"
                write_inventory(Path(save_scope), reference)
                return {**report, "status": "scope-saved", "readback": "passed"}
        return {**report, "status": "ready"}
    except INVALID as error:
        return blocked(report, stage, error)
