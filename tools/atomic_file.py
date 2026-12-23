"""Publish a new file in a trusted directory without replacing an existing name."""

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path


@contextmanager
def new_file(destination: Path) -> Iterator[Path]:
    """Publish a complete file with no replacement, including concurrent writers.

    A caller must choose a trusted parent. Hard links on the same volume give
    no-clobber semantics on Unix and NTFS. Never fall back to an overwriting rename.
    """
    destination = Path(destination)
    if os.path.lexists(destination):
        raise FileExistsError("destination already exists")
    parent = destination.parent
    fd, name = tempfile.mkstemp(dir=parent, prefix=".lifeboat-", suffix=".partial")
    staged = Path(name)
    os.close(fd)
    try:
        yield staged
        with staged.open("rb+") as out:
            os.fsync(out.fileno())
        os.link(staged, destination)
        # Best effort directory durability on platforms supporting directory fsync.
        if hasattr(os, "O_DIRECTORY"):
            with suppress(OSError):
                directory = os.open(parent, os.O_DIRECTORY | os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
    finally:
        with suppress(FileNotFoundError):
            staged.unlink()
