# Lifeboat CLI and Python SDK

The browser app works on its own. For independent verification, use Python 3.10 or newer and an activated virtual environment.

## Install the RC2 wheel / 离线安装命令行工具

Download the [RC2 wheel](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0rc2/lifeboat_recovery-1.0.0rc2-py3-none-any.whl) separately from the browser ZIP. Compare its SHA-256 with the matching entry in [SHA256SUMS.txt](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0rc2/SHA256SUMS.txt). From the folder containing the wheel, run these commands with your saved bundle path.

浏览器版可以独立使用。需要额外检查救生包时，请单独下载上面的 Python 安装包，核对校验值。在已激活的虚拟环境中，进入安装包所在目录，执行以下命令。请把 `project.lifeboat` 换成自己的救生包路径。

```sh
python -m pip install --no-index --no-deps ./lifeboat_recovery-1.0.0rc2-py3-none-any.whl
lifeboat --version
lifeboat verify project.lifeboat
```

Expect version `1.0.0rc2`. A successful check reports `integrity.status` as `passed` and `execution.status` as `not-run`. This checks the retained files without running the project.

## Install from source

If you have the full repository, run the following in the directory containing `pyproject.toml`. The offline browser ZIP lacks the Python source tree.

    python -m pip install .

The core package has no third-party runtime dependencies. Building from source may download build dependencies. You can also run `python -m tools` directly from a source checkout. The package has no PyPI release.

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

See the [CLI profiles and constraints](https://github.com/yind473-wq/Lifeboat/blob/v1.0.0rc2/README.md#v04-preview-independent-verification-cli). Docker is not a proof of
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
