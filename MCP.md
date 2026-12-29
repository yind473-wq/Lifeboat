# Lifeboat for AI agents

The optional adapter is a local stdio server using MCP Python SDK v1. It exposes four read-only operations. The core package needs no MCP dependency. The adapter has no HTTP endpoint and makes no calls to AI providers.

## Attach a private workspace

Install from a reviewed checkout into a dedicated virtual environment. The optional dependency may require network access during installation. Use the installed lab from [SDK.md](SDK.md) to generate sample inputs.

```sh
python -m pip install '.[mcp]'
python -I examples/first_recovery.py --keep mcp-lab
lifeboat-mcp --workspace /absolute/path/to/mcp-lab/inputs
```

A client normally starts the process itself. Adjust the absolute paths and client-specific configuration. Windows uses `Scripts/lifeboat-mcp.exe`.

```json
{
  "mcpServers": {
    "lifeboat": {
      "command": "/absolute/path/to/venv/bin/lifeboat-mcp",
      "args": ["--workspace", "/absolute/path/to/mcp-lab/inputs"]
    }
  }
}
```

| Tool | Parameters | What the client may infer |
| --- | --- | --- |
| `verify_project_bundle` | `bundle` | `integrity.status` covers declared file content |
| `verify_project_handoff` | `bundle`, `sidecar` | `binding` ties the record to the exact inner archive, `integrity` checks retained files |
| `plan_project_recovery` | `inventory`, `bundles`, optional `expect` | Coverage, minimum source count, exposure and plan ID |
| `assess_project_components` | `inventory`, `contract`, `bundles`, optional `expect` and `expect_contract` | Aggregate reachability. Check `project_status` separately from `status` |

Example arguments for `plan_project_recovery` with the lab files follow.

```json
{
  "inventory": "inventory.json",
  "bundles": ["recent.lifeboat", "older.lifeboat"],
  "expect": "00cb12737f3a71376a6f19e45d7aa86aa1d57d93d934709040bb44a314fa3fb0"
}
```

With just the recent copy, expect `incomplete` and 2 available files. With both, expect `ready` and 4. The caller supplies the filenames. Add `"contract": "contract.json"` to try component assessment. For real evidence, collect reference IDs independently when the project is known good. Require explicit pin checks for decisions that depend on trusted identity. A client should stop on `blocked`, missing fields, unknown schema or transport errors. Ask the user to review a local plan before any separate recovery or execution. No MCP tool can perform a write, fetch, salvage, execution or directory listing.

## Boundary

Workspace paths must be relative. Only regular `.lifeboat` and `.json` files of the expected kind are accepted. Absolute paths, traversal, symlinks and wrong extensions are rejected. Keep only approved inputs in a dedicated private directory. The server runs with your permissions and assumes a trusted directory, no competing writers and no attacker-controlled hard links. Use OS isolation for stronger separation.

Results contain no project notes, source text or path mapping. Failures redact underlying errors. Path validation uses `lifeboat.mcp-error.v1`. Counts, sizes, status and fingerprints can still reveal metadata. The client sees the arguments and might upload arguments or results according to its own data policy. Do not expose the process to remote clients. The [stdio smoke test](tests/mcp_smoke.py) negotiates a real session against synthetic inputs. Individual commercial AI clients and MCP SDK v2 remain unverified.
