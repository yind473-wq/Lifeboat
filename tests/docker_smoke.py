"""Run only with an explicitly preloaded Python Docker image ID."""

import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

from tools.verify import verify

image = sys.argv[1]
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "fixture.lifeboat"
    for source, expected in [(b"print(42)\n", "passed"), (b"def broken(\n", "failed")]:
        row = {
            "path": "nested/main.py",
            "bytes": len(source),
            "sha256": hashlib.sha256(source).hexdigest(),
        }
        m = {
            "schema": "lifeboat.bundle.v1",
            "files": [row],
            "omitted": [],
            "sensitiveFilesIncluded": False,
        }
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("lifeboat.json", json.dumps(m))
            z.writestr("project/nested/main.py", source)
        r = verify(p, "python-compile", image)
        print(json.dumps(r))
        assert r["integrity"]["status"] == "passed"
        assert r["execution"]["status"] == expected, r
