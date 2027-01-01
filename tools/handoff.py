#!/usr/bin/env python3
"""Verify a handoff sidecar against an exact bundle, without executing project code."""

import argparse
import hashlib
import json
import re
from pathlib import Path

if __package__:
    from .archive import MAX_ARCHIVE, parse_json, read_small, regular_file, require
    from .verify import verify
else:
    # Isolated script mode (-I) omits even the script's own directory.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from archive import MAX_ARCHIVE, parse_json, read_small, regular_file, require
    from verify import verify

FIELDS = {"goal", "decisions", "completed", "pending", "checks"}
MAX_SIDECAR = 256 * 1024


def check(bundle, sidecar):
    """Keep the v1 SDK and CLI report independent of recovery guidance."""
    report, _ = check_with_counts(bundle, sidecar)
    return report


def check_with_counts(bundle, sidecar):
    """Return retained and omitted counts only from the verified snapshot."""
    counts = None
    result = {
        "schema": "lifeboat.handoff-check.v1",
        "binding": "failed",
        "integrity": "not-run",
        "execution": "not-run",
        "authenticity": "not-established",
    }
    try:
        bundle, sidecar = Path(bundle), Path(sidecar)
        record = parse_json(read_small(sidecar, MAX_SIDECAR))
        require(
            isinstance(record, dict) and record.get("schema") == "lifeboat.handoff.v1",
            "unsupported handoff",
        )
        require(
            set(record)
            == {
                "schema",
                "createdAt",
                "bundle",
                "context",
                "frameworks",
                "verification",
                "authenticity",
            },
            "unexpected record fields",
        )
        require(
            isinstance(record["createdAt"], str) and len(record["createdAt"]) <= 64,
            "invalid creation time",
        )
        require(
            isinstance(record["context"], dict) and set(record["context"]) == FIELDS,
            "invalid context fields",
        )
        require(
            all(
                isinstance(v, str)
                and len(v) <= 4000
                and not any(ord(c) < 32 and c not in "\t\r\n" for c in v)
                for v in record["context"].values()
            ),
            "invalid context values",
        )
        require(
            isinstance(record["frameworks"], list)
            and len(record["frameworks"]) <= 32
            and all(isinstance(v, str) and len(v) <= 100 for v in record["frameworks"]),
            "invalid frameworks",
        )
        require(
            record["verification"]
            == {"integrity": "not-independently-verified", "execution": "not-run"}
            and record["authenticity"] == "not-established",
            "unsupported verification claims",
        )
        b = record["bundle"]
        require(
            isinstance(b, dict)
            and set(b) == {"name", "bytes", "sha256"}
            and b["name"] == "project.lifeboat",
            "invalid bundle reference",
        )
        require(
            type(b["bytes"]) is int
            and 0 <= b["bytes"] <= MAX_ARCHIVE
            and isinstance(b["sha256"], str)
            and re.fullmatch("[0-9a-f]{64}", b["sha256"]),
            "invalid bundle digest",
        )
        # Copy a single bounded snapshot so the exact bytes checked are also verified.
        import tempfile

        with tempfile.TemporaryDirectory(prefix="lifeboat-handoff-") as tmp:
            snapshot = Path(tmp) / "project.lifeboat"
            h = hashlib.sha256()
            total = 0
            with regular_file(bundle, MAX_ARCHIVE) as src, snapshot.open("wb") as dst:
                while chunk := src.read(1024 * 1024):
                    total += len(chunk)
                    require(total <= b["bytes"], "bundle length mismatch")
                    h.update(chunk)
                    dst.write(chunk)
            require(
                total == b["bytes"] and h.hexdigest() == b["sha256"],
                "bundle SHA-256 or length mismatch",
            )
            result["binding"] = "passed"
            report = verify(snapshot)
            integrity = report["integrity"]
            result["integrity"] = integrity["status"]
            if result["integrity"] == "passed":
                counts = (integrity["files"], integrity["omitted"])
            else:
                result["reason"] = "bundle integrity check failed"
    except (ValueError, OSError, UnicodeError, RecursionError) as exc:
        result["reason"] = str(exc)
    return result, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle")
    parser.add_argument("sidecar")
    args = parser.parse_args()
    result = check(args.bundle, args.sidecar)
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result["binding"] == result["integrity"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
