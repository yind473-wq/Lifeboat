"""Public Python SDK. Versioned JSON Schemas describe report fields and statuses."""

from os import PathLike
from pathlib import Path
from typing import Any, Literal, TypeAlias

_Path: TypeAlias = str | PathLike[str]
_Sources: TypeAlias = list[str] | list[Path] | list[_Path] | tuple[_Path, ...]
_Report: TypeAlias = dict[str, Any]
__version__: str

def compact_bundle(bundle: _Path, *, expect: str, output: _Path | None = None) -> _Report: ...
def inventory_bundle(bundle: _Path, *, output: _Path | None = None) -> _Report: ...
def inventory_repository(
    repo: _Path = ".", *, output: _Path | None = None, details: bool = False
) -> _Report: ...
def snapshot_repository(
    repo: _Path = ".", *, output: _Path, expect: str | None = None, details: bool = False
) -> _Report: ...
def drill_repository(
    repo: _Path = ".",
    *,
    against: _Path | None = None,
    contract: _Path | None = None,
    expect_contract: str | None = None,
    fail_on_omissions: bool = False,
    details: bool = False,
) -> _Report: ...
def audit_repository(repo: _Path = ".") -> _Report: ...
def verify_bundle(bundle: _Path) -> _Report: ...
def verify_handoff(bundle: _Path, sidecar: _Path) -> _Report: ...
def execute_bundle(
    bundle: _Path,
    *,
    profile: Literal["python-compile", "python-test", "node-build", "node-test"],
    image: str,
    timeout: int = 120,
) -> _Report: ...
def vite_contract(manifest: _Path, *, output: _Path, prefix: str = "") -> _Report: ...
def triage(
    inventory: _Path,
    sources: _Sources,
    *,
    contract: _Path,
    expect: str | None = None,
    expect_contract: str | None = None,
    entries: list[str] | tuple[str, ...] | None = None,
    save_scope: _Path | None = None,
    allow_salvage: bool = False,
    details: bool = False,
) -> _Report: ...
def rescue(
    inventory: _Path,
    bundles: _Sources,
    *,
    expect: str | None = None,
    output: _Path | None = None,
    details: bool = False,
) -> _Report: ...
def salvage(
    inventory: _Path,
    archives: _Sources,
    *,
    expect: str,
    output: _Path | None = None,
    details: bool = False,
) -> _Report: ...
def reserve(
    inventory: _Path,
    bundles: _Sources,
    *,
    expect: str,
    output: _Path | None = None,
    details: bool = False,
) -> _Report: ...
def replay_recovery(
    receipt: _Path, inventory: _Path, sources: _Sources, *, expect: str, result: _Path
) -> _Report: ...
def restore_bundle(bundle: _Path, *, output: _Path, expect: str) -> _Report: ...
def protocol_schema(name: str) -> _Report: ...
