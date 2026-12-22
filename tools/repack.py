"""Measure and losslessly compact a verified bundle without editing the source.

The manifest is a member too. Preserve its original bytes including private
metadata and unknown fields. ZIP timestamps, comments, extra fields and packing
can change, so exact-byte handoff records still require the original archive.
"""

import os
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from .archive import INVALID, Bundle, Member, checked_bundle, hash_entry, require
from .atomic_file import new_file
from .inventory import Inventory
from .output import zip_entry, zip_size
from .report import base, blocked


class Measure:
    """Count compressed bytes in bounded chunks. No ZIP or project data on disk."""

    def __init__(self):
        self.compressor = zlib.compressobj(zlib.Z_DEFAULT_COMPRESSION, zlib.DEFLATED, -15)
        self.size = 0

    def write(self, block):
        self.size += len(self.compressor.compress(block))

    def finish(self):
        return self.size + len(self.compressor.flush())


@dataclass(frozen=True)
class Choice:
    member: Member
    compressed_size: int

    @property
    def deflate(self) -> bool:
        return self.compressed_size < self.member.size


def members(source: Bundle):
    size = source.archive.names["lifeboat.json"].file_size
    yield Member("lifeboat.json", size, source.manifest_digest)
    for f in source.files:
        yield Member("project/" + f.path, f.size, f.digest)


def transfer(source: Bundle, member: Member, sink):
    digest = hash_entry(source.archive, member.path, member.size, sink)
    require(digest == member.digest, "input changed during compaction")


def measure(source: Bundle):
    for member in members(source):
        counter = Measure()
        transfer(source, member, counter)
        yield Choice(member, min(counter.finish(), member.size))


def write_copy(staged, source, plan):
    with zipfile.ZipFile(staged, "w", allowZip64=False) as archive:
        for choice in plan:
            info = zip_entry(choice.member.path)
            if choice.deflate:
                info.compress_type = zipfile.ZIP_DEFLATED
            with archive.open(info, "w") as sink:
                transfer(source, choice.member, sink)
            require(info.compress_size == choice.compressed_size, "unexpected compressed size")


def compact_bundle(bundle, *, expect, output=None):
    """Select stored or raw DEFLATE per entry. Only publish an actual reduction."""
    report = {
        **base("lifeboat.compact.v1"),
        "handoff": "keep-original-archive",
    }
    stage = "verify-source"
    try:
        with checked_bundle(Path(bundle)) as source:
            inventory = Inventory.from_bundle(source)
            pin = inventory.pin
            if pin != expect:
                return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
            stage = "measure"
            original = os.fstat(source.archive.stream.fileno()).st_size
            plan = list(measure(source))
            size = zip_size((item.member.path, item.compressed_size) for item in plan)
            deflated = sum(item.deflate for item in plan)
            report.update(
                inventory_id=pin,
                input_bytes=original,
                candidate_bytes=size,
                savings_bytes=max(0, original - size),
                deflated_entries=deflated,
                stored_entries=len(plan) - deflated,
            )
            if size >= original:
                return {**report, "status": "unchanged"}
            if output is None:
                return {**report, "status": "ready"}
            stage = "write-copy"
            with new_file(Path(output)) as staged:
                write_copy(staged, source, plan)
                stage = "readback"
                require(staged.stat().st_size == size, "size mismatch")
                with checked_bundle(staged) as result:
                    require(
                        result.manifest_digest == source.manifest_digest
                        and Inventory.from_bundle(result) == inventory,
                        "manifest or payload mismatch",
                    )
            return {**report, "status": "saved", "readback": "passed"}
    except INVALID as exc:
        return blocked(report, stage, exc)
