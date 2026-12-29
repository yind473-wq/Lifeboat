"""Opt-in offline limits and interruption experiments on disposable test data.

Run as an ordinary Linux user with at least 400 MiB free under TMPDIR.
Only an explicitly created child receives the simulated crash. The parent
inspects staged files and cleans its own temporary directory after each case.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

from recovery import read, write

from tools import __version__, inventory_bundle, rescue, verify_bundle
from tools.archive import MAX_CONTENT, MAX_FILES

SCRIPT = Path(__file__).resolve()


def measure(call, *args, **kw):
    start = time.perf_counter_ns()
    result = call(*args, **kw)
    ms = round((time.perf_counter_ns() - start) / 1e6, 3)
    return result, ms


def rss():
    with open("/proc/self/status") as raw:
        return int(next(line for line in raw if line.startswith("VmHWM:")).split()[1])


def large(path, extra=0):
    """Compress a deterministic single file without holding the payload in RAM."""
    block = bytes(range(256)) * 256
    count, remain = divmod(MAX_CONTENT + extra, len(block))
    digest = hashlib.sha256()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        with z.open("project/large.bin", "w") as f:
            for _ in range(count):
                f.write(block)
                digest.update(block)
            f.write(block[:remain])
            digest.update(block[:remain])
        row = {"path": "large.bin", "bytes": MAX_CONTENT + extra, "sha256": digest.hexdigest()}
        manifest = {
            "schema": "lifeboat.bundle.v1",
            "sensitiveFilesIncluded": False,
            "files": [row],
            "omitted": [],
        }
        z.writestr("lifeboat.json", json.dumps(manifest))
    return digest.hexdigest()


def payload(root):
    source = root / "large"
    digest = large(source)
    reference = root / "inventory.json"
    record, ms = measure(inventory_bundle, source, output=reference)
    assert record["bytes"] == MAX_CONTENT
    output = root / "recovered"
    repair, elapsed = measure(
        rescue, reference, [source, source], expect=record["inventory_id"], output=output
    )
    peak = rss()
    assert repair["status"] == "recovered" and len(repair["sources"]) == 1
    with zipfile.ZipFile(output) as z, z.open("project/large.bin") as restored:
        h = hashlib.sha256()
        while data := restored.read(256 * 1024):
            h.update(data)
        assert h.hexdigest() == digest
    extra = write(root / "extra", {"a": b"x"})
    budget = rescue(reference, [source, source, extra])
    assert budget["status"] == "blocked"
    large(root / "over", 1)
    excess = verify_bundle(root / "over")
    assert excess["integrity"]["status"] == "failed"
    return {
        "expanded_bytes": MAX_CONTENT,
        "archive_bytes": source.stat().st_size,
        "inventory_ms": ms,
        "combined_source_bytes": 2 * MAX_CONTENT,
        "rebuild_ms": elapsed,
        "peak_process_kib": peak,
        "byte_digest_equal": True,
        "combined_one_over": budget["status"],
        "member_one_over": excess["integrity"]["status"],
    }


def many(root):
    files = {f"src/{i}.bin": f"known {i}".encode() for i in range(MAX_FILES)}
    reference = root / "inventory"
    record = inventory_bundle(write(root / "target", files), output=reference)
    sources = []
    for donor in range(8):
        rows = {
            name: (data if i % 8 == donor else b"other")
            for i, (name, data) in enumerate(files.items())
        }
        sources.append(write(root / f"donor{donor}", rows))
    output = root / "out"
    r, elapsed = measure(rescue, reference, sources, expect=record["inventory_id"], output=output)
    peak = rss()
    assert r["status"] == "recovered" and r["minimum_sources_for_available"] == 8
    assert read(output) == files
    too_many = write(root / "over", {**files, "extra": b""})
    reject = verify_bundle(too_many)
    assert reject["integrity"]["status"] == "failed"
    return {
        "files_per_bundle": len(files),
        "bundles": 8,
        "rebuild_ms": elapsed,
        "peak_process_kib": peak,
        "minimum_sources": 8,
        "all_bytes_equal": True,
        "one_extra_entry": reject["integrity"]["status"],
    }


def child(root: Path, mode: str):
    """Cut the test child immediately around the operating system's publication point."""
    link = os.link

    def interrupt(src, dst):
        if mode == "after":
            link(src, dst)
        os.kill(os.getpid(), signal.SIGKILL)

    with patch("tools.atomic_file.os.link", side_effect=interrupt):
        publish(root)
    raise AssertionError("crash injection not reached")


def publish(root):
    pin = inventory_bundle(root / "good")["inventory_id"]
    return rescue(root / "inventory", [root / "good"], output=root / "done", expect=pin)


def interruptions(root):
    import resource

    results = {}
    files = {"work": b"private fixture data" * 1024}
    source = write(root / "good", files)
    inventory_bundle(source, output=root / "inventory")
    final = root / "done"
    for mode in ("before", "after"):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "cut", mode, str(root)], timeout=20, check=False
        )
        assert proc.returncode == -signal.SIGKILL
        partial = list(root.glob(".lifeboat-*.partial"))
        assert len(partial) == 1 and partial[0].stat().st_mode & 0o077 == 0
        assert final.exists() == (mode == "after")
        if final.exists():
            assert read(final) == files
            assert final.samefile(partial[0])
            assert publish(root)["code"] == "output-exists"
        results[mode + "_link"] = {
            "final": "complete" if final.exists() else "absent",
            "private_temporary_names": len(partial),
            "mode": oct(partial[0].stat().st_mode & 0o777),
        }
        partial[0].unlink()
        final.unlink(missing_ok=True)
    original = root.stat().st_mode
    try:
        root.chmod(0o500)
        denied = publish(root)
        assert denied["code"] == "permission-denied"
        results["read_only_directory"] = denied["code"]
    finally:
        root.chmod(original)
    old = resource.getrlimit(resource.RLIMIT_FSIZE)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (1024, old[1]))
        limited = publish(root)
        assert limited["status"] == "blocked"
        results["file_size_limit_1024"] = limited["code"]
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, old)
    assert not final.exists() and not list(root.glob("*.partial"))
    assert publish(root)["status"] == "recovered" and read(final) == files and read(source) == files
    results["retry_bytes_equal"] = True
    return results


def main():
    if not __debug__ or not sys.platform.startswith("linux") or os.getuid() == 0:
        raise SystemExit("Use non-root Linux with assertions enabled")
    experiments = {"payload": payload, "many": many, "interruptions": interruptions}
    if len(sys.argv) == 4 and sys.argv[1] == "cut":
        child(Path(sys.argv[3]), sys.argv[2])
    elif len(sys.argv) == 2:
        with tempfile.TemporaryDirectory(prefix="lifeboat-limits-") as tmp:
            print(json.dumps(experiments[sys.argv[1]](Path(tmp))))
    else:
        report = {
            "version": __version__,
            "system": platform.system(),
            "python": platform.python_version(),
        }
        for name in experiments:
            report[name] = json.loads(
                subprocess.check_output([sys.executable, str(SCRIPT), name], timeout=180)
            )
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
