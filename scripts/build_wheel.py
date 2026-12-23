"""Build twice from fresh, limited input trees and compare installed payloads.

Requires the development build tools, never downloads packages or imports
a target project. Run only from a trusted Lifeboat source checkout.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "lifeboat_recovery"


def package_files():
    inputs = {}
    for pattern in ("*.py", "*.pyi", "py.typed", "retention.json", "schemas/*.json"):
        for filename in (ROOT / "tools").glob(pattern):
            if filename.is_symlink() or not filename.is_file():
                raise ValueError("unexpected build input")
            inputs[filename.relative_to(ROOT / "tools").as_posix()] = filename.read_bytes()
    return inputs


def check_contents(path, expected):
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        if len(names) != len(set(names)) or wheel.testzip() is not None:
            raise ValueError("bad wheel")
        roots = {n.split("/", 1)[0] for n in names}
        metadata = [n for n in roots if n.startswith(PACKAGE + "-") and n.endswith(".dist-info")]
        if len(metadata) != 1 or roots != {PACKAGE, metadata[0]}:
            raise ValueError("unexpected wheel roots")
        actual = {
            p.removeprefix(PACKAGE + "/"): wheel.read(p)
            for p in names
            if p.startswith(PACKAGE + "/")
        }
        if actual != expected:
            raise ValueError("wheel and expected SDK payload differ")
        if wheel.read(metadata[0] + "/licenses/LICENSE") != (ROOT / "LICENSE").read_bytes():
            raise ValueError("license file mismatch")
        if not all(
            metadata[0] + "/" + path in names
            for path in ("entry_points.txt", "METADATA", "RECORD", "WHEEL")
        ):
            raise ValueError("incomplete built metadata")


def build(work: Path, payload: dict, epoch: str) -> Path:
    work.mkdir(mode=0o700)
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copyfile(ROOT / name, work / name)
    for name, raw in payload.items():
        target = work / "tools" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    # A consistent timestamp and permission mask remove host clock and umask effects.
    env = {**os.environ, "SOURCE_DATE_EPOCH": epoch, "PIP_NO_INDEX": "1"}
    process = subprocess.run(
        [sys.executable, "-I", "-m", "build", "--no-isolation", "--wheel", "--outdir", "dist"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if process.returncode:
        raise RuntimeError(process.stdout + process.stderr)
    (path,) = (work / "dist").glob("*.whl")
    check_contents(path, payload)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="a new private output directory")
    args = parser.parse_args()
    if os.path.lexists(args.output):
        parser.error("choose a new output directory")
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "315532800")  # ZIP epoch
    if not epoch.isdecimal() or not 315532800 <= int(epoch) <= 4354819198:
        parser.error("SOURCE_DATE_EPOCH is outside the ZIP time range")
    with tempfile.TemporaryDirectory(prefix="lifeboat-wheel-") as tmp:
        root = Path(tmp)
        payload = package_files()
        mask = os.umask(0o022)
        try:
            a, b = [build(root / name, payload, epoch) for name in ("first", "different-path")]
        finally:
            os.umask(mask)
        content = a.read_bytes()
        if a.name != b.name or content != b.read_bytes():
            raise ValueError("independent builds differ")
        args.output.mkdir(mode=0o700)
        result = args.output / a.name
        with result.open("xb") as dest:
            dest.write(content)
        if result.read_bytes() != content:
            raise OSError("artifact readback failed")
        print(
            json.dumps(
                {
                    "wheel": a.name,
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "equal_builds": 2,
                    "payload_files": len(payload),
                    "source_date_epoch": int(epoch),
                    "python": platform.python_version(),
                    "tools": {p: version(p) for p in ("setuptools", "build", "wheel")},
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
