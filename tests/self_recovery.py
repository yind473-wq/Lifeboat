"""Recover *this trusted Lifeboat checkout* and rebuild from the recovered source.

Requires the development build tools and the installed wheel being tested.
Never use this as an execution harness for arbitrary archives or repositories.
This test has no external archive, project path or command inputs.
"""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import lifeboat_recovery as lb

ROOT = Path(__file__).resolve().parents[1]


def require(check, message):
    if not check:
        raise RuntimeError(message)


def git_archive(commit):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_ALLOW_PROTOCOL="",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
    )
    raw = subprocess.check_output(
        ["git", "-C", str(ROOT), "archive", "--format=zip", commit],
        env=env,
        timeout=60,
    )
    with zipfile.ZipFile(io.BytesIO(raw)) as source:
        return {f.filename: source.read(f) for f in source.infolist() if not f.is_dir()}


def command(folder, *args, python=sys.executable):
    return subprocess.check_output(
        [python, "-I", *args],
        env={**os.environ, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"},
        cwd=folder,
        timeout=180,
        text=True,
    )


def trial(temp, wheel):
    reference = temp / "target.json"
    source = lb.inventory_repository(ROOT, output=reference)
    require(source["status"] == "recorded" and source["omitted"] == 0, source)
    pin = source["inventory_id"]
    # Independent Git exporter. Every file is moved under a different top-level folder.
    files = git_archive(source["commit"])
    require(len(files) == source["files"], "archive excludes tracked data")
    inputs = [temp / "one.zip", temp / "two.zip"]
    available = []
    for index, path in enumerate(inputs):
        with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for name in sorted(files)[index::2]:
                z.writestr(f"mirror-{index}/{name}", files[name])
        partial = lb.salvage(reference, [path], expect=pin, output=temp / "must-not-exist")
        require(
            partial["status"] == "incomplete" and not (temp / "must-not-exist").exists(), partial
        )
        available.append(partial["available_files"])
    bundle = temp / "recovered.lifeboat"
    receipt = lb.salvage(reference, inputs, expect=pin, output=bundle)
    require(
        receipt["status"] == "recovered" and receipt["counts"]["remapped"] == len(files), receipt
    )
    evidence = temp / "receipt.json"
    evidence.write_bytes(json.dumps(receipt).encode())
    compact = temp / "compact.lifeboat"
    probe = lb.compact_bundle(bundle, expect=pin)
    size = lb.compact_bundle(bundle, expect=pin, output=compact)
    require(
        probe["status"] == "ready" and size == {**probe, "status": "saved", "readback": "passed"},
        size,
    )
    require(compact.stat().st_size < bundle.stat().st_size, "expected compressible project")
    replay = lb.replay_recovery(evidence, reference, inputs[::-1], expect=pin, result=compact)
    require(replay["status"] == "passed", replay)
    restored = temp / "project.zip"
    unpack = lb.restore_bundle(compact, expect=pin, output=restored)
    require(unpack["status"] == "restored", unpack)
    project = temp / "recovered"
    project.mkdir(mode=0o700)
    with zipfile.ZipFile(restored) as archive:
        require(sorted(archive.namelist()) == sorted(files), "unexpected project paths")
        for name, expected in files.items():
            data = archive.read(name)
            require(data == expected, "Git export and recovered bytes differ")
            # Only trusted names from the independent Git tree can become a destination.
            target = project / name
            require(target.resolve().is_relative_to(project), "invalid project path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(data)

    # Only after the complete Git comparison, run this project's own build commands.
    command(project, "scripts/build_web.py", "--check")
    rebuilt = temp / "dist"
    build = json.loads(command(project, "scripts/build_wheel.py", "--output", str(rebuilt)))
    package = rebuilt / build["wheel"]
    require(
        wheel.name == package.name and wheel.read_bytes() == package.read_bytes(), "wheel mismatch"
    )
    env = temp / "installed"
    command(temp, "-m", "venv", str(env))
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    command(temp, "-m", "pip", "install", "--no-deps", "--no-index", str(package), python=python)
    example = json.loads(command(project, "examples/first_recovery.py", python=python))
    require(example["combined"] == 4 and example["replay"] == "passed", example)
    # Validate public interoperability examples against the newly installed package.
    spec = (project / "FORMAT.md").read_text(encoding="utf-8")
    for key in ("inventory_id", "contract_id", "plan_id"):
        require(example[key] in spec, f"outdated example value for {key}")
    for note in ("SDK.md", "MCP.md", "docs/STORAGE.md"):
        require(example["inventory_id"] in (project / note).read_text(encoding="utf-8"), note)
    return {
        "commit": source["commit"],
        "inventory_id": pin,
        "plan_id": receipt["plan_id"],
        "files": len(files),
        "bytes": source["bytes"],
        "single_input_coverage": available,
        "single_input_writes": 0,
        "recovered_from_moved_paths": receipt["counts"]["remapped"],
        "compact": size,
        "git_archive_equal": True,
        "reversed_input_replay": replay["status"],
        "offline_page_rebuild_equal": True,
        "page_sha256": hashlib.sha256(files["index.html"]).hexdigest(),
        "wheel_rebuild_equal": True,
        "rebuilt": build,
        "fresh_install_lab": example,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wheel", type=Path, required=True, help="wheel built from this clean commit"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="lifeboat-self-") as work:
        print(json.dumps(trial(Path(work).resolve(), args.wheel.resolve(strict=True)), indent=2))
