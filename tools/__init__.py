"""Lifeboat recovery SDK: reports are versioned JSON-compatible dictionaries."""

import subprocess
from pathlib import Path

from .audit import audit as _audit
from .capture import inventory_repository, snapshot_repository
from .components import triage
from .drill import drill_repository
from .handoff import check as _check
from .output import restore_bundle
from .protection import reserve
from .protocol import protocol_schema
from .recovery import inventory_bundle, rescue
from .repack import compact_bundle
from .replay import replay_recovery
from .salvage_zip import salvage
from .verify import PROFILES
from .verify import verify as _verify
from .vite import vite_contract

__version__ = "1.1.0.dev0"
__all__ = [
    "compact_bundle",
    "snapshot_repository",
    "triage",
    "drill_repository",
    "vite_contract",
    "inventory_repository",
    "restore_bundle",
    "protocol_schema",
    "inventory_bundle",
    "rescue",
    "reserve",
    "salvage",
    "replay_recovery",
    "verify_bundle",
    "verify_handoff",
    "audit_repository",
    "execute_bundle",
    "__version__",
]


def verify_bundle(bundle):
    """Verify archive integrity without executing project code."""
    return _verify(Path(bundle))


def verify_handoff(bundle, sidecar):
    """Check a handoff's exact bundle binding and independent integrity."""
    return _check(Path(bundle), Path(sidecar))


def audit_repository(repo="."):
    """Inspect committed Git metadata only; return a blocked report on read failure."""
    try:
        return _audit(Path(repo))
    except (OSError, ValueError, subprocess.SubprocessError):
        return {
            "schema": "lifeboat.repository-audit.v1",
            "audit": {"status": "blocked"},
            "execution": {"status": "not-run"},
            "reason": "unable to read committed Git tree",
        }


def execute_bundle(bundle, *, profile, image, timeout=120):
    """Explicit opt-in to a fixed offline Docker profile on a disposable host."""
    if profile not in PROFILES or not isinstance(image, str) or not image:
        raise ValueError("a supported profile and image are required")
    if type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError("timeout must be 1–600 seconds")
    return _verify(Path(bundle), profile, image, timeout)
