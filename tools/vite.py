"""Convert existing Vite build output metadata into a data-only recovery contract."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .archive import INVALID, MAX_FILES, parse_json, read_small, require, safe_path
from .atomic_file import new_file
from .contract import MAX_CONTRACT, MAX_EDGES, SCHEMA, Contract, traverse
from .inventory import canonical
from .report import base, blocked


def from_vite(manifest, prefix="") -> dict:
    """Require all reachable imports, including lazy chunks, CSS and listed assets."""
    require(isinstance(manifest, dict) and 0 < len(manifest) <= MAX_FILES, "invalid Vite manifest")
    directory = safe_path(prefix) + "/" if prefix else ""

    def output(name):
        return safe_path(directory + safe_path(name))

    roots, files, graph = set(), {}, defaultdict(set)
    for key, chunk in manifest.items():
        require(
            isinstance(chunk, dict)
            and "file" in chunk
            and type(chunk.get("isEntry", False)) is bool,
            "invalid Vite chunk",
        )
        files[key] = output(chunk["file"])
    references = 0
    for key, chunk in manifest.items():
        path = files[key]
        if chunk.get("isEntry"):
            # For a Vite HTML entry the manifest's file field is its JS output.
            if key.lower().endswith(".html"):
                html = output(key)
                roots.add(html)
                if path != html:
                    graph[html].add(path)
            else:
                roots.add(path)
        for field in ("imports", "dynamicImports", "css", "assets"):
            names = chunk.get(field, [])
            require(isinstance(names, list), "invalid Vite dependency list")
            references += len(names)
            require(references <= MAX_EDGES, "too many Vite references")
            for value in names:
                if field in ("imports", "dynamicImports"):
                    require(isinstance(value, str) and value in files, "unknown Vite chunk")
                    graph[path].add(files[value])
                else:
                    graph[path].add(output(value))
    reachable = traverse(roots, graph)
    data = {
        "schema": SCHEMA,
        "entrypoints": sorted(roots),
        "edges": [[a, b] for a in sorted(graph) if a in reachable for b in sorted(graph[a])],
    }
    require(len(canonical(data)) + 1 <= MAX_CONTRACT, "generated contract too large")
    Contract.parse(data)
    return data


def vite_contract(manifest, *, output, prefix="") -> dict:
    """Create a new, portable contract. Never import a Vite config or run a build."""
    report = base("lifeboat.contract-export.v1")
    stage = "read-vite-manifest"
    try:
        data = from_vite(parse_json(read_small(Path(manifest), MAX_CONTRACT)), prefix)
        contract = Contract.parse(data)
        stage = "write-contract"
        with new_file(Path(output)) as staged:
            staged.write_bytes(canonical(data) + b"\n")
            require(Contract.read(staged) == contract, "contract readback failed")
        return {
            **report,
            "status": "saved",
            "contract_id": contract.pin,
            "entrypoints": len(contract.roots),
            "edges": len(contract.edges),
        }
    except INVALID as exc:
        return blocked(report, stage, exc)
