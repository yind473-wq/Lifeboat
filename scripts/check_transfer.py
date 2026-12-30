"""Check a browser-exported Lifeboat transfer ZIP offline. No project code is run."""

import argparse
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

# Use the verifier in this trusted checkout even under python -I.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.archive import INVALID, checked_directory, hash_entry
from tools.handoff import MAX_SIDECAR, check_with_counts

MIB = 1024 * 1024
BROWSER_LIMIT = 80 * MIB
# An exported 80 MiB bundle can exceed the browser input limit after wrapping.
MAX_TRANSFER = BROWSER_LIMIT + MIB
LIMITS = {"project.lifeboat": BROWSER_LIMIT, "handoff.json": MAX_SIDECAR, "HANDOFF.md": MAX_SIDECAR}


class TransferError(ValueError):
    """A fixed, safe diagnostic without user-controlled paths or notes."""


def stage_transfer(source: Path, folder: Path) -> int:
    # Use the SDK's bounded reader so conflicting local headers and central
    # directory records are rejected before reporting an archive as restorable.
    with checked_directory(source, None) as (reader, names):
        size = os.fstat(reader.stream.fileno()).st_size
        if size > MAX_TRANSFER:
            raise TransferError("The transfer exceeds 81 MiB. Check the original export.")
        # Browser exports have a smaller directory than general bundles and no comment.
        reader.stream.seek(-22, os.SEEK_END)
        signature, length, comment = struct.unpack("<4s8xI4xH", reader.stream.read(22))
        if signature != b"PK\x05\x06" or comment or length > 256 * 1024:
            raise TransferError("Unsupported ZIP directory. Use the original browser export.")
        if names.keys() != LIMITS.keys():
            raise TransferError(
                "Select the original ZIP with project.lifeboat, handoff.json and HANDOFF.md "
                "at its root. For a bundle alone use python -I tools/verify.py project.lifeboat."
            )
        for name, limit in LIMITS.items():
            if names[name].file_size > limit:
                raise TransferError(f"Oversized {name}. Request the original browser export.")

        # Check all three payloads, but only write the two fixed names needed by the SDK.
        hash_entry(reader, "HANDOFF.md", names["HANDOFF.md"].file_size)
        for name in ("project.lifeboat", "handoff.json"):
            with (folder / name).open("xb") as output:
                hash_entry(reader, name, names[name].file_size, output)
    return size


def recovery_hint(source: Path, size: int) -> str:
    """Choose how to open a verified transfer without changing the original file."""
    steps = ["Keep the original."]
    if not source.name.lower().endswith(".zip"):
        steps.append("Add .zip to the name of a copy.")
    if size > BROWSER_LIMIT:
        steps.append(
            "The ZIP exceeds 80 MiB. Extract it into a new folder and open "
            "project.lifeboat separately."
        )
    else:
        steps.append(
            "Select only the ZIP in the source app. In v1.0.0, extract the ZIP into a new "
            "folder and open project.lifeboat."
        )
    return " ".join(steps)


def diagnose(source: Path) -> dict[str, str | int]:
    result: dict[str, str | int] = {
        "archive": "failed",
        "binding": "not-run",
        "integrity": "not-run",
        "execution": "not-run",
        "authenticity": "not-established",
    }
    try:
        with tempfile.TemporaryDirectory(prefix="lifeboat-transfer-") as directory:
            folder = Path(directory)
            size = stage_transfer(source, folder)
            result["archive"] = "passed"
            check, counts = check_with_counts(folder / "project.lifeboat", folder / "handoff.json")
        result["binding"] = check["binding"]
        result["integrity"] = check["integrity"]
        # The SDK's free-form reason can contain a local path. Only emit fixed advice.
        if result["binding"] != "passed":
            hint = (
                "Use project.lifeboat and handoff.json from the same export. "
                "If the record is invalid, request a fresh transfer."
            )
        elif counts is None:
            hint = "The bundle failed verification. Keep the original and try another backup."
        else:
            files, omitted = counts
            result.update(files=files, omitted=omitted)
            hint = (
                recovery_hint(source, size)
                if files
                else "This transfer contains no project files. Keep it and try another backup "
                "or export the original project again."
            )
    except TransferError as exc:
        hint = str(exc)
    except OSError:
        hint = "Check file access and free space in the temporary directory, then retry."
    except INVALID:
        hint = "Cannot read the archive. Keep the original and obtain another copy."
    result["next_step"] = hint
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transfer", type=Path, help="path to lifeboat-transfer.zip")
    result = diagnose(parser.parse_args().transfer)
    print(json.dumps(result, indent=2))
    return 0 if all(result[k] == "passed" for k in ("archive", "binding", "integrity")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
