"""Fetch 15 public Git commits for the Lifeboat field exercise. No checkout."""

import argparse
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CASES = Path(__file__).with_name("cases.json")
ALLOWED = {
    "pallets/flask",
    "expressjs/express",
    "BurntSushi/ripgrep",
    "spf13/cobra",
    "apple/swift-argument-parser",
}


def fetch(task):
    folder, slug, oid = task
    if slug not in ALLOWED or not re.fullmatch("[0-9a-f]{40}", oid):
        raise ValueError("invalid commit or repository")
    folder.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="https", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=" + str(folder / "no-hooks"), *args],
            cwd=folder,
            timeout=150,
            env=env,
        )

    git("init", "--quiet", "--template=")
    git(
        "fetch",
        "--quiet",
        "--depth=1",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-auto-maintenance",
        f"https://github.com/{slug}.git",
        oid,
    )
    if git("rev-parse", "FETCH_HEAD^{commit}").strip().decode() != oid:
        raise ValueError("unexpected Git response")
    git("update-ref", "--no-deref", "HEAD", oid)
    print(slug, oid, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    root = parser.parse_args().new_directory.resolve()
    root.mkdir(mode=0o700)
    cases = json.loads(CASES.read_bytes())
    tasks = [
        (root / row[k]["commit"], repo, row[k]["commit"])
        for repo, row in cases.items()
        for k in ("near", "target", "far")
    ]
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(fetch, tasks))
