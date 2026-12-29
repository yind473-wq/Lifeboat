#!/usr/bin/env python3
"""Read-only recovery audit of committed Git objects. Never runs project code."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath

if __package__:
    from .archive import parse_json
    from .atomic_file import new_file
    from .git_source import blobs, tree
    from .retention import sensitive_name
else:
    # Isolated script mode (-I) omits even the script's own directory.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from archive import parse_json
    from atomic_file import new_file
    from git_source import blobs, tree
    from retention import sensitive_name

MAX_ENTRIES = 50000
MAX_MANIFEST = 512 * 1024
LOCKS = {
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "bun.lock": "bun",
    "bun.lockb": "bun",
}
INFO = {"large-tracked-file", "root-readme-not-found", "lfs-configuration-present"}


def ancestors(path):
    p = PurePosixPath(path).parent
    while True:
        yield p
        if p == p.parent:
            break
        p = p.parent


def inspect_manifest(path, raw, regular, issues):
    try:
        data = parse_json(raw)
        if not isinstance(data, dict):
            raise ValueError("manifest not object")
    except (ValueError, RecursionError):
        issues["manifest-unreadable"] += 1
        return
    managers = set()
    for parent in ancestors(path):
        managers = {manager for lock, manager in LOCKS.items() if str(parent / lock) in regular}
        if managers:
            break
    declared = data.get("packageManager")
    expected = declared.split("@", 1)[0] if isinstance(declared, str) else None
    if "packageManager" in data and expected not in LOCKS.values():
        issues["node-manager-unsupported"] += 1
    if not managers:
        issues["node-lockfile-missing"] += 1
    elif len(managers) > 1:
        issues["node-lockfile-conflict"] += 1
    elif expected in LOCKS.values() and expected not in managers:
        issues["node-manager-mismatch"] += 1


def audit(repo):
    repo = Path(repo)
    commit, entries = tree(repo, MAX_ENTRIES)
    issues, counts, regular = Counter(), Counter(), {}
    for entry in entries:
        path = entry.path
        counts["tracked_entries"] += 1
        if sensitive_name(path):
            issues["possible-sensitive-filename"] += 1
        if entry.mode == "160000":
            issues["submodule-external-content"] += 1
            continue
        if entry.mode == "120000":
            issues["symlink-not-portable"] += 1
            continue
        counts["regular_files"] += 1
        counts["tracked_bytes"] += entry.size
        if entry.size >= 50 * 1024 * 1024:
            issues["large-tracked-file"] += 1
        regular[path] = entry
    if "README.md" not in regular and "README" not in regular:
        issues["root-readme-not-found"] += 1
    manifests = [p for p in regular if PurePosixPath(p).name == "package.json"]
    counts["node_manifests"] = len(manifests)
    if len(manifests) > 500:
        raise ValueError("too many package manifests")
    # Read only bounded metadata in one subprocess, independent of project count.
    metadata = []
    if ".gitattributes" in regular and regular[".gitattributes"].size <= MAX_MANIFEST:
        metadata.append(regular[".gitattributes"])
    for p in manifests:
        if regular[p].size > MAX_MANIFEST:
            issues["manifest-unreadable"] += 1
        else:
            metadata.append(regular[p])
    if metadata:
        with blobs(repo, metadata) as batch:
            for entry in metadata:
                raw = b"".join(batch.chunks(entry))
                if entry.path == ".gitattributes":
                    if b"filter=lfs" in raw:
                        issues["lfs-configuration-present"] += 1
                    continue
                inspect_manifest(entry.path, raw, regular, issues)
    rows = [
        {"code": code, "count": count, "severity": "info" if code in INFO else "warning"}
        for code, count in sorted(issues.items())
    ]
    return {
        "schema": "lifeboat.repository-audit.v1",
        "commit": commit,
        "scope": "committed-git-tree-only",
        "audit": {
            "status": "attention" if any(r["severity"] == "warning" for r in rows) else "clear"
        },
        "counts": dict(counts),
        "issues": rows,
        "execution": {"status": "not-run"},
        "integrity": {"status": "not-run"},
        "authenticity": "not-established",
        "limitations": [
            "static metadata heuristics only",
            "no secret content scan, dependency download or build",
            "no proof of reproducibility or portability",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--output", type=Path)
    p.add_argument("--fail-on", choices=["none", "warnings"], default="none")
    a = p.parse_args()
    try:
        result = audit(a.repo)
    except (OSError, ValueError, subprocess.SubprocessError):
        result = {
            "schema": "lifeboat.repository-audit.v1",
            "audit": {"status": "blocked"},
            "execution": {"status": "not-run"},
            "reason": "unable to read committed Git tree",
        }
    data = json.dumps(result, indent=2, ensure_ascii=True) + "\n"
    if a.output:
        try:
            with new_file(a.output) as staged:
                staged.write_bytes(data.encode("utf-8"))
        except OSError:
            p.exit(1, "cannot create report, choose a new path in a writable directory\n")
    else:
        print(data, end="")
    state = result["audit"]["status"]
    return int(state == "blocked" or (state == "attention" and a.fail_on == "warnings"))


if __name__ == "__main__":
    raise SystemExit(main())
