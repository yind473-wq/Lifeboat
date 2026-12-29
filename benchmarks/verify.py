"""Compare verification time and I/O on a deterministic uncompressed v1 bundle.

Run from a checkout with Python 3.10+. Each measurement uses a fresh process.
The optional baseline points to a separate trusted Lifeboat checkout.
"""

import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
import json, sys, time
from tools import verify_bundle
def writes():
    try:
        with open('/proc/self/io') as f:
            return int(dict(x.split(':') for x in f)['wchar'])
    except (OSError, KeyError):
        return 0

start_io = writes()
started = time.perf_counter()
r = verify_bundle(sys.argv[1])
elapsed = time.perf_counter() - started
io = writes() - start_io
assert r["integrity"]["status"] == "passed", r
try:
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_kib = rss//1024 if sys.platform == 'darwin' else rss
except ImportError:
    rss_kib = None
# On Linux, ru_maxrss can include the parent's footprint at fork.
if sys.platform.startswith("linux"):
    with open("/proc/self/status") as f:
        rss_kib = int(next(s for s in f if s.startswith("VmHWM:")).split()[1])
print(json.dumps(dict(ms=round(elapsed*1000, 3), peak_kib=rss_kib,
                      write_chars=io if sys.platform.startswith("linux") else None)))
"""


def fixture(path, count, size):
    body = b"x" * min(size, 65536)
    repeats, extra = divmod(size, len(body))
    assert not extra
    h = hashlib.sha256()
    for _ in range(repeats):
        h.update(body)
    digest = h.hexdigest()
    rows = [{"path": f"data/{i}.bin", "bytes": size, "sha256": digest} for i in range(count)]
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "lifeboat.json",
            json.dumps({"schema": "lifeboat.bundle.v1", "files": rows, "omitted": []}),
        )
        for row in rows:
            with z.open("project/" + row["path"], "w") as f:
                for _ in range(repeats):
                    f.write(body)


def benchmark(checkouts, runs):
    results = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "probe.lifeboat"
        for count, size in [(1, 64 * 1024**2), (2000, 128)]:
            fixture(path, count, size)
            records = {key: [] for key in checkouts}
            for _ in range(runs):
                for label, directory in checkouts.items():
                    data = subprocess.check_output(
                        [sys.executable, "-B", "-c", PROBE, str(path)], cwd=directory, timeout=90
                    )
                    records[label].append(json.loads(data))
            for label, values in records.items():
                medians = {
                    key: statistics.median(v[key] for v in values)
                    for key in values[0]
                    if values[0][key] is not None
                }
                results.append(
                    {
                        "version": label,
                        "files": count,
                        "bytes_each": size,
                        "median": medians,
                        "samples": values,
                    }
                )
    return {
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "runs": runs,
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    checkouts = {"current": ROOT}
    if args.baseline:
        checkouts["baseline"] = args.baseline.resolve()
    print(json.dumps(benchmark(checkouts, args.runs), indent=2))
