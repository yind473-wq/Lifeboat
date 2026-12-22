"""Record, or package, the retained files of a pinned committed Git tree."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .archive import INVALID, MAX_CONTENT, MAX_FILES, Member, check_paths, checked_bundle, require
from .audit import sensitive_name
from .git_source import Batch, Entry, blobs, tree
from .inventory import Inventory, Omission
from .output import build_zip, new_file, write_inventory
from .report import base, blocked

POLICY = "lifeboat.git-retention.v1"
EXCLUDED_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".gradle", ".build"}
# Heuristics for accidental inclusion, never a guarantee that credentials are absent.
SIGNALS = re.compile(
    rb"-----BEGIN (?:[A-Z0-9 ]{1,24} )?PRIVATE KEY-----"
    rb"|(?:gh[pousr]_|github_pat_)[a-z0-9_]{30}"
    rb"|(?:sk-[a-z0-9_-]{24}|AKIA[A-Z0-9]{16})"
    rb"""|(?:api[_-]?key|auth[_-]?token|access[_-]?token|password|secret)["']?"""
    rb"""[ \t]{0,16}[:=][ \t]{0,16}["']?[a-z0-9_+/=.-]{12}""",
    re.IGNORECASE,
)


def omit_reason(entry: Entry) -> str | None:
    if entry.mode == "160000":
        return "submodule"
    if entry.mode == "120000":
        return "symlink"
    parts = entry.path.lower().split("/")
    if any(re.fullmatch(r"lifeboat-reserve-[0-9]+", part) for part in parts[:-1]):
        return "sensitive-name"
    if EXCLUDED_DIRS.intersection(parts[:-1]):
        return "dependency-directory"
    if (
        sensitive_name(entry.path)
        or parts[-1]
        in {"id_ecdsa", "id_dsa", ".netrc", ".git-credentials", "secrets.json", ".dockercfg"}
        or parts[-1].endswith((".jks", ".keystore", ".mobileprovision"))
    ):
        return "sensitive-name"
    return None


def inspect_blob(batch: Batch, entry: Entry) -> Member | Omission:
    digest = hashlib.sha256()
    tail, reason = b"", None
    for block in batch.chunks(entry):
        digest.update(block)
        if not tail and block.startswith(b"version https://git-lfs.github.com/spec/v1"):
            reason = "lfs-pointer"
        if reason is None and SIGNALS.search(tail + block):
            reason = "sensitive-content"
        tail = block[-256:]
    if reason:
        return Omission(entry.path, entry.size, reason)
    return Member(entry.path, entry.size, digest.hexdigest())


@dataclass
class Capture:
    repo: Path
    commit: str
    target: Inventory
    retained: list[Entry]

    @classmethod
    def read(cls, repo) -> Capture:
        root = Path(repo).resolve(strict=True)
        commit, entries = tree(root, MAX_FILES * 2)
        check_paths(e.path for e in entries)
        candidates, omitted = [], []
        for entry in entries:
            reason = omit_reason(entry)
            if reason:
                omitted.append(Omission(entry.path, entry.size, reason))
            else:
                candidates.append(entry)
        require(sum(e.size for e in candidates) <= MAX_CONTENT, "tracked content exceeds limit")
        retained, files = [], []
        with blobs(root, candidates) as batch:
            for entry in candidates:
                item = inspect_blob(batch, entry)
                if isinstance(item, Omission):
                    omitted.append(item)
                else:
                    files.append(item)
                    retained.append(entry)
        return cls(root, commit, Inventory.create(files, omitted), retained)

    def summary(self, details=False):
        result = {
            "scope": "committed-git-blobs-only",
            "commit": self.commit,
            "policy": POLICY,
            **self.target.summary(),
            "exclusions": dict(sorted(Counter(o.reason for o in self.target.omitted).items())),
            "executable_modes_not_preserved": sum(e.mode == "100755" for e in self.retained),
        }
        if details:
            result["omissions"] = [o.as_dict() for o in self.target.omitted]
        return result

    def publish(self, output: Path) -> None:
        # A separate pass reads immutable object IDs. Re-check all output against
        # the first pass, even if the branch, index or worktree has since moved.
        entries = iter(self.retained)
        with new_file(output) as staged:
            with blobs(self.repo, self.retained) as batch:

                def copy(member, sink):
                    entry = next(entries)
                    require(member.path == entry.path, "inconsistent snapshot")
                    for block in batch.chunks(entry):
                        sink.write(block)

                build_zip(staged, self.target, copy)
            with checked_bundle(staged) as check:
                require(Inventory.from_bundle(check) == self.target, "snapshot readback mismatch")


def inventory_repository(repo=".", *, output=None, details=False) -> dict:
    """Create a reference independently of a backup from committed Git content."""
    report = base("lifeboat.record.v1")
    stage = "read-repository"
    try:
        capture = Capture.read(repo)
        report.update(capture.summary(details))
        if output is not None:
            stage = "write-inventory"
            write_inventory(Path(output), capture.target)
        return {**report, "status": "read" if output is None else "recorded"}
    except INVALID as exc:
        return blocked(report, stage, exc)


def snapshot_repository(repo=".", *, output, expect=None, details=False) -> dict:
    """Write a deterministic portable snapshot after a second pass and readback."""
    report = base("lifeboat.snapshot.v1")
    stage = "read-repository"
    try:
        capture = Capture.read(repo)
        report.update(capture.summary(details))
        if expect is not None and expect != capture.target.pin:
            return {**report, "status": "blocked", "stage": "trust", "code": "pin-mismatch"}
        stage = "write-bundle"
        capture.publish(Path(output))
        return {
            **report,
            "status": "saved",
            "readback": "passed",
            "pin_checked": expect is not None,
        }
    except INVALID as exc:
        return blocked(report, stage, exc)
