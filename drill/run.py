"""GitHub composite entrypoint. Import only the trusted, pinned action checkout."""

import json
import os
import sys
from pathlib import Path


def main():
    if not sys.flags.isolated:
        raise SystemExit("run with python3 -I")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools import drill_repository
    from tools.mcp_server import workspace_file

    try:
        root = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        name = os.environ.get("LIFEBOAT_CONTRACT")
        contract = workspace_file(root, name, ".json") if name else None
        strict = os.environ.get("LIFEBOAT_STRICT", "false").lower()
        if strict not in ("true", "false"):
            raise ValueError("invalid policy")
        # Only the default opts out. An explicit empty CI variable must fail closed.
        expected = os.environ.get("LIFEBOAT_EXPECT_CONTRACT", "unbound")
        report = drill_repository(
            root,
            contract=contract,
            expect_contract=None if expected == "unbound" else expected,
            fail_on_omissions=strict == "true",
        )
    except (OSError, KeyError, ValueError, RuntimeError):
        report = {
            "schema": "lifeboat.drill.v1",
            "status": "blocked",
            "stage": "action-input",
            "code": "invalid-data",
            "execution": "not-run",
            "authenticity": "not-established",
        }
    print(json.dumps(report, indent=2))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
