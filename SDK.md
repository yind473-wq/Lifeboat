# Lifeboat CLI and Python SDK (1.0.0)

Download `lifeboat_recovery-1.0.0-py3-none-any.whl` and `SHA256SUMS.txt`
from the [v1.0.0 release](https://github.com/yind473-wq/Lifeboat/releases/tag/v1.0.0).
After checking the wheel's SHA-256, install it in a Python 3.10+ virtual environment:

    python -m pip install --no-index --no-deps ./lifeboat_recovery-1.0.0-py3-none-any.whl
    lifeboat --version

From a reviewed checkout with Python 3.10 or newer:

    python -m pip install .

There are no runtime third-party Python dependencies. The packaging backend
may require a network download; this is not a PyPI publication. Use a virtual
environment when installing. The source checkout also supports
python -m tools without installation.

## Commands

    lifeboat --version
    lifeboat verify project.lifeboat
    lifeboat handoff project.lifeboat handoff.json
    lifeboat audit --repo .
    lifeboat audit --repo . --fail-on warnings

JSON reports are written to stdout; redirect to a file if needed. Exit 0
means the requested operation passed its stated policy, 1 means failed or
blocked (or audit warnings under strict policy), and 2 means invalid CLI
arguments. The default audit does not fail on heuristic warnings.

Execution is a separate, explicit command. Only use a disposable Linux host
with a trusted, preloaded Docker image ID or digest:

    lifeboat execute project.lifeboat --profile python-compile --image sha256:YOUR_IMAGE_ID

Profiles and constraints are described in README. Docker is not a proof of
safety. An execution pass only covers the chosen profile, not all features.

## SDK

    from lifeboat_recovery import verify_bundle, verify_handoff, audit_repository

    result = verify_bundle("project.lifeboat")
    if result["integrity"]["status"] == "passed":
        print("Archive content matches manifest; execution not run.")

    handoff = verify_handoff("project.lifeboat", "handoff.json")
    audit = audit_repository(".")

Optional execute_bundle accepts keyword-only profile, image and timeout
arguments and deliberately opts into execution. The other SDK functions
do not run project code. Results preserve the existing versioned schemas
and are JSON-compatible. The SDK is preview API, not a stable 1.0 contract.
Comparison, bundle creation and recovery planning remain browser features.
The existing tools/verify.py, tools/handoff.py and tools/audit.py scripts
remain available.
