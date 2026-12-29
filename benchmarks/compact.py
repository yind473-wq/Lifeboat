"""Run fresh Linux processes on synthetic bundles. No execution or extraction on disk."""

import hashlib
import json
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import __version__, compact_bundle, inventory_bundle  # noqa: E402
from tools.archive import CHUNK, MAX_CONTENT, MAX_FILES  # noqa: E402

CASES = ("zeros-150MiB", "small-5000", "mixed-16MiB")


def fixture(path, kind):
    rng = random.Random(52421)
    count = MAX_FILES if kind == "small-5000" else 2 if kind == "mixed-16MiB" else 1
    size = 128 if count == MAX_FILES else (8 << 20) if count == 2 else MAX_CONTENT
    rows = []
    with zipfile.ZipFile(path, "x") as z:
        for i in range(count):
            name = f"数据/{i}.bin"
            digest = hashlib.sha256()
            with z.open("project/" + name, "w") as sink:
                for pos in range(0, size, CHUNK):
                    n = min(CHUNK, size - pos)
                    block = rng.randbytes(n) if i % 2 else bytes(n)
                    sink.write(block)
                    digest.update(block)
            rows.append({"path": name, "bytes": size, "sha256": digest.hexdigest()})
        doc = {
            "schema": "lifeboat.bundle.v1",
            "files": rows,
            "omitted": [],
            "sensitiveFilesIncluded": False,
        }
        z.writestr("lifeboat.json", json.dumps(doc, ensure_ascii=False).encode())


def equal(source, copy):
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(copy) as b:
        assert len(a.namelist()) == len(b.namelist()) and set(a.namelist()) == set(b.namelist())
        for name in a.namelist():
            with a.open(name) as x, b.open(name) as y:
                while data := x.read(CHUNK):
                    assert y.read(CHUNK) == data
                assert not y.read(1)


def trial(root, case):
    source, copy = root / "input", root / "copy"
    fixture(source, case)
    pin = inventory_bundle(source)["inventory_id"]
    start = time.perf_counter_ns()
    preview = compact_bundle(source, expect=pin)
    split = time.perf_counter_ns()
    saved = compact_bundle(source, expect=pin, output=copy)
    end = time.perf_counter_ns()
    with open("/proc/self/status") as status:
        peak = int(next(row for row in status if row.startswith("VmHWM:")).split()[1])
    assert preview["status"] == "ready"
    assert saved == {**preview, "status": "saved", "readback": "passed"}
    assert copy.stat().st_size == saved["candidate_bytes"]
    equal(source, copy)
    return {
        "input_bytes": source.stat().st_size,
        "output_bytes": copy.stat().st_size,
        "stored_entries": saved["stored_entries"],
        "deflated_entries": saved["deflated_entries"],
        "preview_ms": round((split - start) / 1e6, 3),
        "save_ms": round((end - split) / 1e6, 3),
        "peak_process_kib": peak,
        "member_bytes_equal": True,
    }


if __name__ == "__main__":
    if not __debug__ or not sys.platform.startswith("linux"):
        raise SystemExit("Use Linux with assertions enabled")
    if len(sys.argv) > 1:
        if sys.argv[1] not in CASES:
            raise SystemExit("unknown fixture")
        with tempfile.TemporaryDirectory(prefix="lifeboat-compress-") as tmp:
            print(json.dumps(trial(Path(tmp), sys.argv[1])))
    else:
        results = {}
        for case in CASES:
            runs = [
                json.loads(
                    subprocess.check_output(
                        [sys.executable, str(Path(__file__).resolve()), case], timeout=180
                    )
                )
                for _ in range(3)
            ]
            results[case] = {
                "runs": runs,
                "median_preview_ms": statistics.median(r["preview_ms"] for r in runs),
                "median_save_ms": statistics.median(r["save_ms"] for r in runs),
                "max_peak_kib": max(r["peak_process_kib"] for r in runs),
            }
        print(
            json.dumps(
                {
                    "version": __version__,
                    "python": platform.python_version(),
                    "zlib": zlib.ZLIB_RUNTIME_VERSION,
                    "platform": platform.system(),
                    "results": results,
                },
                indent=2,
            )
        )
