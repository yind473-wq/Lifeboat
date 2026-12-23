"""Write new files only. No project path ever becomes the output destination."""

from __future__ import annotations

import hashlib
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import IO

from .archive import CHUNK, INVALID, MAX_ARCHIVE, MAX_META, Member, checked_bundle, require
from .atomic_file import new_file
from .inventory import Inventory, canonical
from .report import base, blocked

Copy = Callable[[Member, IO[bytes]], None]


def write_inventory(destination: Path, target: Inventory) -> None:
    with new_file(destination) as staged:
        staged.write_bytes(target.as_bytes())
        require(Inventory.read(staged) == target, "inventory readback mismatch")


def zip_entry(name: str):
    entry = zipfile.ZipInfo(name)
    entry.create_system = 3  # stable Unix metadata, even on Windows
    entry.external_attr = 0o100600 << 16
    return entry


def bundle_metadata(target: Inventory, title=None) -> dict:
    manifest = target.manifest()
    if title is not None:
        manifest["name"] = title
    return manifest


def stored_size(target: Inventory, title=None) -> int:
    """Bytes for build_zip's seekable, stored ZIP sans extra fields or comments."""
    sizes = [("lifeboat.json", len(canonical(bundle_metadata(target, title))))]
    sizes.extend(("project/" + f.path, f.size) for f in target.files)
    return zip_size(sizes)


def zip_size(sizes) -> int:
    """Seekable non-ZIP64 output. Count encoded names in both directory and local records."""
    return 22 + sum(30 + 46 + 2 * len(name.encode()) + size for name, size in sizes)


def build_zip(path: Path, target: Inventory, copy: Copy, *, bundle=True, title=None) -> None:
    """Deterministic stored ZIP. Only use a private staging location."""
    with zipfile.ZipFile(path, "w", allowZip64=False) as archive:
        if bundle:
            manifest = canonical(bundle_metadata(target, title))
            require(len(manifest) <= MAX_META, "manifest too large")
            archive.writestr(zip_entry("lifeboat.json"), manifest)
        for member in target.files:
            name = ("project/" if bundle else "") + member.path
            with archive.open(zip_entry(name), "w") as sink:
                copy(member, sink)
    require(path.stat().st_size <= MAX_ARCHIVE, "output archive too large")


def publish_bundle(destination: Path, target: Inventory, copy: Copy) -> None:
    """Only link the new output after independent full readback against the target."""
    with new_file(destination) as staged:
        build_zip(staged, target, copy)
        with checked_bundle(staged) as check:
            require(Inventory.from_bundle(check) == target, "bundle readback mismatch")


def verify_project_zip(path: Path, target: Inventory) -> None:
    """Re-read every byte of a newly generated, plain ZIP against the independent list."""
    with zipfile.ZipFile(path) as archive:
        require(archive.namelist() == [f.path for f in target.files], "restored path mismatch")
        for member in target.files:
            digest = hashlib.sha256()
            size = 0
            with archive.open(member.path) as source:
                while data := source.read(CHUNK):
                    digest.update(data)
                    size += len(data)
                    require(size <= member.size, "restored file overrun")
            require((size, digest.hexdigest()) == member.key, "restored bytes differ")


def restore_bundle(bundle, *, output, expect) -> dict:
    """Restore to a new ordinary ZIP. Never expand into a live working tree."""
    report = base("lifeboat.restore.v1")
    stage = "verify-source"
    try:
        with checked_bundle(Path(bundle)) as source:
            target = Inventory.from_bundle(source)
            if expect != target.pin:
                return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
            stage = "write-project"
            with new_file(Path(output)) as staged:
                build_zip(staged, target, source.copy, bundle=False)
                verify_project_zip(staged, target)
        return {**report, "status": "restored", "readback": "passed", **target.summary()}
    except INVALID as exc:
        return blocked(report, stage, exc)
