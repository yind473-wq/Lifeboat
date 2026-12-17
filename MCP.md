# Lifeboat MCP adapter (v0.9 preview)

This optional adapter uses the MCP Python SDK v1 API and local stdio transport.
It is not a hosted HTTP service or an account integration. The v1 dependency
range is intentional; v2 compatibility has not been established.

## Install

From a reviewed Lifeboat checkout, in a virtual environment:

    python -m pip install '.[mcp]'

Run:

    lifeboat-mcp --workspace /absolute/path/to/dedicated-bundles

For a desktop MCP client that supports a local stdio server, use the absolute
path to the virtual environment's executable. Example client configuration:

    {
      "mcpServers": {
        "lifeboat": {
          "command": "/absolute/path/to/venv/bin/lifeboat-mcp",
          "args": ["--workspace", "/absolute/path/to/dedicated-bundles"]
        }
      }
    }

Client configuration syntax and support vary. On Windows use the actual
Scripts/lifeboat-mcp.exe path. The server does not expose an HTTP endpoint,
so clients requiring remote MCP cannot connect to it directly.

## Tools

- verify_project_bundle(bundle): verify a workspace-relative .lifeboat file.
- verify_project_handoff(bundle, sidecar): verify a workspace-relative bundle
  and .json sidecar binding. No notes are returned.

Results preserve the existing verification schemas, but failure reasons are
redacted; path validation failures use lifeboat.mcp-error.v1. No project code
execution, directory listing, source export, file edits or Git audit is
exposed through MCP. Integrity does not establish provenance or build success.

## Trust boundary

Use a dedicated directory containing only selected files, not your home
directory, and do not expose the process to untrusted remote clients.
Absolute paths, traversal, wrong extensions and symlinks are rejected.
The workspace is a logical restriction, not an OS sandbox: the process
runs with your user permissions and assumes no hostile concurrent
filesystem changes or attacker-controlled hardlinks. Use OS isolation
when appropriate. Archive and sidecar parsing use the core verifier limits.
The adapter does not itself send files over the network; an AI client may
send returned tool reports to its provider according to its own settings.

The optional integration is tested in CI using an actual MCP stdio session
with synthetic fixtures. Individual third-party clients are not certified.
Core CLI/SDK works without MCP installed.
