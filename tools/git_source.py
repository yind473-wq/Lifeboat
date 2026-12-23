"""Read a single local Git tree using plumbing only.

No checkouts, archive filters, smudge commands, submodule updates or lazy fetch.
The Git binary, repository configuration and .git directory must be trusted.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

if __package__:
    from .archive import CHUNK, require
else:
    from archive import CHUNK, require

TIMEOUT = 45
OBJECT_ID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
TREE_LIMIT = 16 * 1024**2


@contextmanager
def reader(
    repo: Path, *args: str, stdin: int | IO[bytes] = subprocess.DEVNULL
) -> Iterator[IO[bytes]]:
    """Bound a streaming subprocess without buffering unbounded Git output."""
    # Do not inherit a different GIT_DIR, object store, index or config parameters.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_ALLOW_PROTOCOL="",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        LC_ALL="C",
    )
    cmd = [
        "git",
        "--no-pager",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "protocol.allow=never",
        "-C",
        str(repo.resolve(strict=True)),
        *args,
    ]
    with subprocess.Popen(
        cmd, env=env, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        if proc.stdout is None:
            raise OSError("unavailable Git pipe")
        timer = threading.Timer(TIMEOUT, proc.kill)
        timer.daemon = True
        timer.start()
        try:
            yield proc.stdout
            require(not proc.stdout.read(1), "unexpected additional Git output")
            require(proc.wait() == 0, "local Git read failed")
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
            timer.join()


def git(repo: Path, *args: str, limit=TREE_LIMIT) -> bytes:
    with reader(repo, *args) as stdout:
        data = stdout.read(limit + 1)
        require(len(data) <= limit, "Git response too large")
        return data


@dataclass(frozen=True, slots=True)
class Entry:
    path: str
    mode: str
    oid: str
    size: int


def tree(repo: Path, limit: int) -> tuple[str, list[Entry]]:
    # Prevent accidentally capturing an entire parent repository from a subdirectory.
    require(git(repo, "rev-parse", "--show-prefix", limit=4096) == b"\n", "use a repository root")
    oid = git(repo, "rev-parse", "--verify", "HEAD^{commit}", limit=80).strip()
    require(OBJECT_ID.fullmatch(oid), "invalid commit")
    commit = oid.decode("ascii")
    raw = git(repo, "ls-tree", "-rlz", "--full-tree", commit)
    require(raw.count(b"\0") <= limit and (not raw or raw.endswith(b"\0")), "invalid tree size")
    entries = []
    for row in raw.split(b"\0")[:-1]:
        header, name = row.split(b"\t", 1)
        mode, kind, obj, size = header.split()
        require(len(obj) == len(oid) and OBJECT_ID.fullmatch(obj), "invalid object ID")
        if mode == b"160000":
            require(kind == b"commit" and size == b"-", "invalid gitlink")
            length = 0
        else:
            require(
                mode in (b"100644", b"100755", b"120000") and kind == b"blob" and size.isdigit(),
                "unsupported entry",
            )
            length = int(size)
        entries.append(Entry(name.decode(), mode.decode(), obj.decode(), length))
    return commit, sorted(entries, key=lambda entry: entry.path)


class Batch:
    """Consume each requested object once in order, checking its Git object identity."""

    def __init__(self, stream):
        self.stream = stream

    def chunks(self, entry: Entry) -> Iterator[bytes]:
        expected = f"{entry.oid} blob {entry.size}\n".encode("ascii")
        require(self.stream.readline(128) == expected, "missing or inconsistent Git object")
        algorithm = "sha1" if len(entry.oid) == 40 else "sha256"
        digest = hashlib.new(algorithm, usedforsecurity=False)
        digest.update(f"blob {entry.size}\0".encode("ascii"))
        remaining = entry.size
        while remaining:
            chunk = self.stream.read(min(remaining, CHUNK))
            require(chunk, "truncated Git object")
            remaining -= len(chunk)
            digest.update(chunk)
            yield chunk
        require(
            self.stream.read(1) == b"\n" and digest.hexdigest() == entry.oid, "invalid Git object"
        )


@contextmanager
def blobs(repo: Path, entries: list[Entry]) -> Iterator[Batch]:
    # Sending object IDs through a bounded scratch file avoids stdin/stdout pipe
    # deadlocks for large trees. No project content is written by this reader.
    with tempfile.TemporaryFile() as request:
        request.writelines((entry.oid + "\n").encode("ascii") for entry in entries)
        request.seek(0)
        with reader(repo, "cat-file", "--batch", stdin=request) as stdout:
            yield Batch(stdout)
