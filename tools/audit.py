#!/usr/bin/env python3
"""Read-only recovery audit of committed Git objects. Never runs project code."""

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath

if __package__:
    from .git_source import git
else:
    # Isolated script mode (-I) omits even the script's own directory.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from git_source import git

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


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


def sensitive_name(path):
    n = PurePosixPath(path).name.lower()
    if n in (".env.example", ".env.sample", ".env.template", ".env.dist"):
        return False
    return (
        n == ".env"
        or n.startswith(".env.")
        or n in ("id_rsa", "id_ed25519", "credentials.json", ".npmrc", ".pypirc")
        or n.endswith((".p12", ".pfx", ".key", ".pem"))
    )


def ancestors(path):
    p = PurePosixPath(path).parent
    while True:
        yield p
        if p == p.parent:
            break
        p = p.parent


def audit(repo):
    commit = git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError("invalid commit ID")
    records = git(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", commit).split(b"\0")
    if len(records) - 1 > MAX_ENTRIES:
        raise ValueError("too many tracked entries")
    issues, counts, regular = Counter(), Counter(), {}
    for record in records:
        if not record:
            continue
        header, name = record.split(b"\t", 1)
        mode, typ, oid, size = header.split()
        path = name.decode("utf-8", errors="surrogateescape")
        counts["tracked_entries"] += 1
        if sensitive_name(path):
            issues["possible-sensitive-filename"] += 1
        if mode == b"160000":
            issues["submodule-external-content"] += 1
            continue
        if mode == b"120000":
            issues["symlink-not-portable"] += 1
            continue
        if typ != b"blob":
            continue
        length = int(size)
        counts["regular_files"] += 1
        counts["tracked_bytes"] += length
        if length >= 50 * 1024 * 1024:
            issues["large-tracked-file"] += 1
        regular[path] = (oid.decode("ascii"), length)
    if "README.md" not in regular and "README" not in regular:
        issues["root-readme-not-found"] += 1
    if ".gitattributes" in regular:
        oid, size = regular[".gitattributes"]
        if size <= MAX_MANIFEST and b"filter=lfs" in git(repo, "cat-file", "blob", oid):
            issues["lfs-configuration-present"] += 1
    manifests = sorted(p for p in regular if PurePosixPath(p).name == "package.json")
    counts["node_manifests"] = len(manifests)
    if len(manifests) > 500:
        raise ValueError("too many package manifests")
    for p in manifests:
        oid, size = regular[p]
        if size > MAX_MANIFEST:
            issues["manifest-unreadable"] += 1
            continue
        try:
            data = json.loads(
                git(repo, "cat-file", "blob", oid).decode("utf-8"), object_pairs_hook=unique
            )
            if not isinstance(data, dict):
                raise ValueError("manifest not object")
        except (ValueError, UnicodeError, RecursionError):
            issues["manifest-unreadable"] += 1
            continue
        managers = set()
        for parent in ancestors(p):
            managers = {manager for lock, manager in LOCKS.items() if str(parent / lock) in regular}
            if managers:
                break
        declared = data.get("packageManager")
        expected = declared.split("@", 1)[0] if isinstance(declared, str) else None
        if declared is not None and expected not in LOCKS.values():
            issues["node-manager-unsupported"] += 1
        if not managers:
            issues["node-lockfile-missing"] += 1
        elif len(managers) > 1:
            issues["node-lockfile-conflict"] += 1
        elif expected in LOCKS.values() and expected not in managers:
            issues["node-manager-mismatch"] += 1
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
        a.output.write_text(data, encoding="utf-8")
    else:
        print(data, end="")
    state = result["audit"]["status"]
    return int(state == "blocked" or (state == "attention" and a.fail_on == "warnings"))


if __name__ == "__main__":
    raise SystemExit(main())
