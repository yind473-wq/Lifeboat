"""Check a browser-exported Lifeboat transfer ZIP offline. No project code is run."""

import argparse
import json
import os
import stat
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

# Use the verifier in this trusted checkout even under python -I.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import verify_handoff
from tools.handoff import MAX_SIDECAR

MIB = 1024 * 1024
BROWSER_LIMIT = 80 * MIB
# An exported 80 MiB bundle can exceed the browser input limit after wrapping.
MAX_TRANSFER = BROWSER_LIMIT + MIB
LIMITS = {"project.lifeboat": BROWSER_LIMIT, "handoff.json": MAX_SIDECAR, "HANDOFF.md": MAX_SIDECAR}


class TransferError(ValueError):
    """A fixed, safe diagnostic without user-controlled paths or notes."""


def check_directory(stream) -> int:
    """Bound central-directory allocation before zipfile constructs its entry list."""
    size = os.fstat(stream.fileno()).st_size
    if size > MAX_TRANSFER:
        raise TransferError("The transfer exceeds 81 MiB. Check the original export and its size.")
    # Browser exports have one ordinary ZIP directory, no ZIP64 and no comment.
    if size < 22:
        raise TransferError("Incomplete transfer ZIP. Obtain a complete copy.")
    stream.seek(-22, os.SEEK_END)
    signature, disk, start, entries, total, length, offset, comment = struct.unpack(
        "<4s4H2IH", stream.read(22)
    )
    if (
        signature != b"PK\x05\x06"
        or disk
        or start
        or comment
        or entries != total
        or length > 256 * 1024
        or offset + length != size - 22
    ):
        raise TransferError(
            "Invalid or unsupported ZIP directory. Use the original browser export."
        )
    if total != len(LIMITS):
        raise TransferError("Expected exactly three files. Select the original transfer ZIP.")
    return size


def stage_transfer(source: Path, folder: Path) -> int:
    if not source.is_file():
        raise TransferError("Select an existing transfer ZIP file.")
    with source.open("rb") as stream:
        size = check_directory(stream)
        with zipfile.ZipFile(stream) as archive:
            copy_parts(archive, folder)
    return size


def copy_parts(archive: zipfile.ZipFile, folder: Path) -> None:
    entries = archive.infolist()
    if len(entries) != len(LIMITS) or {i.orig_filename for i in entries} != set(LIMITS):
        raise TransferError(
            "Select the original transfer ZIP with exactly project.lifeboat, handoff.json "
            "and HANDOFF.md at its root. Use lifeboat verify for a bundle alone."
        )
    for name, limit in LIMITS.items():
        info = archive.getinfo(name)
        if (
            stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
            or info.flag_bits & 1
            or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or info.file_size > limit
        ):
            raise TransferError(
                f"Unsupported or oversized {name}. Request the original browser export."
            )
    # Use only fixed destination names. Read through EOF for ZIP CRC checks.
    for name in LIMITS:
        with archive.open(name) as reader:
            if name == "HANDOFF.md":
                reader.read()
                continue
            with (folder / name).open("xb") as output:
                while chunk := reader.read(MIB):
                    output.write(chunk)


def diagnose(source: Path) -> dict[str, str]:
    result = {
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
            check = verify_handoff(folder / "project.lifeboat", folder / "handoff.json")
        result["binding"] = check["binding"]
        result["integrity"] = check["integrity"]
        # The SDK's free-form reason can contain a local path. Only emit fixed advice.
        if result["binding"] != "passed":
            hint = (
                "Use project.lifeboat and handoff.json from the same export. "
                "If the record is invalid, request a fresh transfer."
            )
        elif result["integrity"] != "passed":
            hint = "The bundle failed verification. Keep the original and try another backup."
        elif size > BROWSER_LIMIT:
            hint = "The ZIP exceeds 80 MiB. Extract a copy and open project.lifeboat separately."
        else:
            hint = "Open the transfer in the source app. In v1.0.0 extract a copy and open project.lifeboat."
    except TransferError as exc:
        hint = str(exc)
    except OSError:
        hint = "Check file access and free space in the temporary directory, then retry."
    except (
        zipfile.BadZipFile,
        ValueError,
        EOFError,
        RuntimeError,
        zlib.error,
        struct.error,
        OverflowError,
    ):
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
