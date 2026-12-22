"""Compare static Git metadata audit on a synthetic multi-package repository.

Only run a reviewed --baseline checkout. All Git writes target a new temporary
repository with system/global config disabled and no remote.
"""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

PROBE = """
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tools import audit_repository
started = time.perf_counter()
r = audit_repository(sys.argv[2])
elapsed = time.perf_counter() - started
assert r['audit']['status'] == 'clear'
assert r['counts']['node_manifests'] == int(sys.argv[3])
assert r['execution']['status'] == 'not-run'
print(json.dumps(dict(ms=round(1000*elapsed,3),report=r)))
"""


def measure(checkouts, count, runs):
    samples = {key: [] for key in checkouts}
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="")
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        (folder / "README.md").write_text("fixture")
        (folder / "package-lock.json").write_text("{}")
        for i in range(count):
            target = folder / f"lib-{i}"
            target.mkdir()
            (target / "package.json").write_text(
                json.dumps({"name": target.name, "packageManager": "npm@10"})
            )
        for args in [
            ["init", "-q"],
            ["add", "."],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "fixture",
            ],
        ]:
            subprocess.run(["git", *args], cwd=folder, check=True, env=env, timeout=30)
        reference = None
        for i in range(runs):
            order = list(checkouts.items())
            if i % 2:
                order.reverse()
            for key, path in order:
                data = subprocess.check_output(
                    [sys.executable, "-I", "-B", "-c", PROBE, str(path), directory, str(count)],
                    env=env,
                    timeout=90,
                )
                result = json.loads(data)
                if reference is None:
                    reference = result["report"]
                assert result["report"] == reference
                samples[key].append(result["ms"])
    return {
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "git": subprocess.check_output(["git", "--version"], text=True).strip(),
        "manifests": count,
        "runs": runs,
        "same_report": True,
        "median_ms": {key: statistics.median(values) for key, values in samples.items()},
        "samples_ms": samples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--manifests", type=int, default=500)
    args = parser.parse_args()
    if not 1 <= args.manifests <= 500 or not 1 <= args.runs <= 100:
        parser.error("use 1–500 manifests and 1–100 repetitions")
    roots = {"current": Path(__file__).resolve().parents[1]}
    if args.baseline:
        roots["baseline"] = args.baseline.resolve(strict=True)
    print(json.dumps(measure(roots, args.manifests, args.runs), indent=2))
