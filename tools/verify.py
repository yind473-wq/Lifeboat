#!/usr/bin/env python3
"""Verify a Lifeboat v1 bundle; optionally run a fixed offline Docker profile."""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import uuid
from contextlib import ExitStack, suppress
from pathlib import Path

if __package__:
    from .archive import INVALID, checked_bundle, require
else:
    # Isolated script mode (-I) omits even the script's own directory.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from archive import INVALID, checked_bundle, require

PROFILES = {
    "python-compile": "python -I -m compileall -q -f .",
    "python-test": "python -I -c 'import unittest,sys; s=unittest.defaultTestLoader.discover(\".\"); n=s.countTestCases(); r=unittest.TextTestRunner(verbosity=2).run(s); sys.exit(0 if n and r.wasSuccessful() else 1)'",
    "node-build": "npm --offline --ignore-scripts run build",
    "node-test": "npm --offline --ignore-scripts test",
}


def inspect_bundle(archive, dest=None):
    with checked_bundle(Path(archive), stage=dest) as bundle:
        scope = sum(
            isinstance(row, dict) and row.get("reason") == "outside-selected-scope"
            for row in bundle.omitted
        )
        return {
            **({"outside_selected_scope": scope} if scope else {}),
            "files": len(bundle.files),
            "omitted": len(bundle.omitted),
            "sensitive_files_included": bundle.private,
        }


def docker_args(source, image, profile, name):
    require(
        re.fullmatch(r"(?:[a-zA-Z0-9._:/-]+@)?sha256:[0-9a-f]{64}", image) is not None,
        "use a local image ID or repository@sha256:digest",
    )
    require("," not in str(source), "unsupported workspace path")
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=128",
        "--memory=512m",
        "--cpus=1",
        "--user=65534:65534",
        "--tmpfs",
        "/work:rw,exec,nosuid,nodev,mode=1777,size=256m",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,mode=1777,size=64m",
        "--mount",
        f"type=bind,src={source},dst=/input,readonly",
        "--workdir=/work",
        "--env=HOME=/tmp",
        "--env=npm_config_cache=/tmp/npm",
        "--entrypoint=/bin/sh",
        image,
        "-c",
        "cp -R /input/. /work/ && " + PROFILES[profile],
    ]


def execute(source, image, profile, timeout):
    name = "lifeboat-" + uuid.uuid4().hex
    args = docker_args(source, image, profile, name)
    if not shutil.which("docker"):
        return {"status": "blocked", "reason": "Docker CLI not available"}
    try:
        # No inherited project environment, host credentials, Docker socket or network.
        # Logs are intentionally not persisted; project output may contain secrets.
        p = subprocess.run(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout
        )
        return {
            "status": "passed"
            if p.returncode == 0
            else ("blocked" if p.returncode in (125, 126, 127) else "failed"),
            "exit_code": p.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    except OSError as exc:
        return {"status": "blocked", "reason": type(exc).__name__}
    finally:
        with suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(
                ["docker", "rm", "-f", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )


def verify(archive, profile=None, image=None, timeout=120):
    report = {
        "schema": "lifeboat.verification.v1",
        "integrity": {"status": "not-run"},
        "execution": {"status": "not-run"},
        "authenticity": "not-established",
    }
    try:
        with ExitStack() as stack:
            source = None
            if profile:
                temp = stack.enter_context(tempfile.TemporaryDirectory(prefix="lifeboat-"))
                source = Path(temp) / "project"
                source.mkdir(mode=0o755)
            info = inspect_bundle(Path(archive), source)
            report["integrity"] = {"status": "passed", **info}
            if profile and source is not None:
                # A process umask of 077 must not make the read-only bind mount
                # inaccessible to UID 65534. Keep the outer private temp dir 0700.
                source.chmod(0o755)
                for directory in source.rglob("*"):
                    if directory.is_dir():
                        directory.chmod(0o755)
                report["execution"] = {"profile": profile, "image": image, "status": "blocked"}
                if profile == "python-compile" and not any(source.rglob("*.py")):
                    report["execution"]["reason"] = "no Python source files"
                elif info["sensitive_files_included"]:
                    report["execution"]["reason"] = (
                        "bundle did not explicitly exclude suspected sensitive files"
                    )
                else:
                    report["execution"].update(execute(source, image or "", profile, timeout))
    except INVALID as exc:
        if report["integrity"]["status"] != "passed":
            report["integrity"] = {"status": "failed", "reason": str(exc)}
        else:
            report["execution"]["reason"] = str(exc)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument(
        "--execute",
        choices=PROFILES,
        help="opt in to running untrusted project code; use a disposable Docker host",
    )
    p.add_argument("--image", help="preloaded image ID or digest, no automatic pull")
    p.add_argument("--timeout", type=int, default=120)
    a = p.parse_args()
    if bool(a.execute) != bool(a.image) or not 1 <= a.timeout <= 600:
        p.error("--execute and --image must be paired; timeout must be 1–600 seconds")
    r = verify(a.bundle, a.execute, a.image, a.timeout)
    print(json.dumps(r, ensure_ascii=True, indent=2))
    return (
        0
        if r["integrity"]["status"] == "passed"
        and r["execution"]["status"] in ("not-run", "passed")
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
