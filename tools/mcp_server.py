"""Optional local stdio MCP adapter for Lifeboat. No execution or network tools."""

import argparse
from pathlib import Path, PureWindowsPath

from . import rescue, triage, verify_bundle, verify_handoff
from .recovery import MAX_DONORS


def workspace_file(root, name, suffix):
    """Resolve a relative regular file inside a user-selected trusted directory."""
    if not isinstance(name, str) or not name or len(name) > 4096:
        raise ValueError("invalid workspace-relative path")
    if "\\" in name or ":" in name or any(ord(c) < 32 for c in name):
        raise ValueError("invalid workspace-relative path")
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts) or PureWindowsPath(name).drive:
        raise ValueError("invalid workspace-relative path")
    candidate = root
    for part in parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError("symlinks are not allowed")
    resolved = candidate.resolve(strict=True)
    if (
        not resolved.is_relative_to(root)
        or not resolved.is_file()
        or resolved.suffix.lower() != suffix
    ):
        raise ValueError("expected a regular file of the specified type inside workspace")
    return resolved


def safe_report(report):
    # Avoid returning arbitrary untrusted file paths or exception messages to an AI.
    result = dict(report)
    if "reason" in result:
        result["reason"] = "verification did not pass; use local CLI for details"
    for key in ("integrity", "execution"):
        if isinstance(result.get(key), dict):
            result[key] = dict(result[key])
            if "reason" in result[key]:
                result[key]["reason"] = "verification did not pass; use local CLI for details"
    return result


def create_server(root):
    from mcp.server.fastmcp import FastMCP

    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("workspace must be a directory")
    server = FastMCP("Lifeboat recovery")

    @server.tool()
    def verify_project_bundle(bundle: str) -> dict:
        """Verify a .lifeboat file relative to the configured workspace. Does not run code."""
        try:
            return safe_report(verify_bundle(workspace_file(root, bundle, ".lifeboat")))
        except (OSError, ValueError, RuntimeError):
            return {
                "schema": "lifeboat.mcp-error.v1",
                "status": "blocked",
                "reason": "invalid or unavailable workspace file",
            }

    @server.tool()
    def verify_project_handoff(bundle: str, sidecar: str) -> dict:
        """Verify a relative .lifeboat file and its .json handoff binding. Does not return notes."""
        try:
            return safe_report(
                verify_handoff(
                    workspace_file(root, bundle, ".lifeboat"),
                    workspace_file(root, sidecar, ".json"),
                )
            )
        except (OSError, ValueError, RuntimeError):
            return {
                "schema": "lifeboat.mcp-error.v1",
                "status": "blocked",
                "reason": "invalid or unavailable workspace file",
            }

    @server.tool()
    def plan_project_recovery(
        inventory: str, bundles: list[str], expect: str | None = None
    ) -> dict:
        """Compare 1–8 verified workspace backups to a reference JSON. Returns aggregate
        coverage and a deterministic plan ID. No writes, paths, scripts or project notes.
        Pass a separately retained inventory ID to check the reference.
        """
        try:
            if not 1 <= len(bundles) <= MAX_DONORS:
                raise ValueError("invalid source count")
            reference = workspace_file(root, inventory, ".json")
            donors = [workspace_file(root, name, ".lifeboat") for name in bundles]
            return safe_report(rescue(reference, donors, expect=expect))
        except (OSError, ValueError, RuntimeError):
            return {
                "schema": "lifeboat.mcp-error.v1",
                "status": "blocked",
                "reason": "invalid or unavailable workspace file",
            }

    @server.tool()
    def assess_project_components(
        inventory: str,
        contract: str,
        bundles: list[str],
        expect: str | None = None,
        expect_contract: str | None = None,
    ) -> dict:
        """Assess required entrypoint coverage from verified local bundles. Aggregate data
        only. Check project_status separately from the selected contract. Cannot save a
        scope, run a build or establish trust. Pass independent IDs when available."""
        try:
            if not 1 <= len(bundles) <= MAX_DONORS:
                raise ValueError("invalid source count")
            return safe_report(
                triage(
                    workspace_file(root, inventory, ".json"),
                    [workspace_file(root, name, ".lifeboat") for name in bundles],
                    contract=workspace_file(root, contract, ".json"),
                    expect=expect,
                    expect_contract=expect_contract,
                )
            )
        except (OSError, ValueError, RuntimeError):
            return {
                "schema": "lifeboat.mcp-error.v1",
                "status": "blocked",
                "reason": "invalid or unavailable workspace file",
            }

    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workspace",
        required=True,
        type=Path,
        help="dedicated trusted directory containing only selected project bundles",
    )
    args = parser.parse_args(argv)
    try:
        server = create_server(args.workspace)
    except ImportError:
        parser.error("install the optional MCP extra: python -m pip install '.[mcp]'")
    except (ValueError, OSError, RuntimeError):
        parser.error("workspace directory unavailable")
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
