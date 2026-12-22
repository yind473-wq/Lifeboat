"""An offline interface for build systems to declare required paths and edges.

An edge [A, B] means A needs B. A missing or modified B affects A and every
declared entrypoint transitively depending on A. Cycles are allowed. No dynamic
imports, scripts, glob expansion, network requests, or shell commands.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from .archive import MAX_FILES, check_paths, parse_json, read_small, require, safe_path
from .inventory import fingerprint

SCHEMA = "lifeboat.contract.v1"
MAX_CONTRACT = 1024**2
MAX_EDGES = 10_000
MAX_ROOTS = 256


def traverse(starts, graph):
    """Multi-source BFS. Return a shortest witness to a starting node for each node."""
    parent = dict.fromkeys(sorted(starts))
    queue = deque(parent)
    while queue:
        node = queue.popleft()
        for nxt in graph.get(node, ()):
            if nxt not in parent:
                parent[nxt] = node
                queue.append(nxt)
    return parent


@dataclass(frozen=True)
class Contract:
    roots: tuple[str, ...]
    edges: tuple[tuple[str, str], ...]

    @classmethod
    def read(cls, path) -> Contract:
        return cls.parse(parse_json(read_small(Path(path), MAX_CONTRACT)))

    @classmethod
    def parse(cls, data) -> Contract:
        require(
            isinstance(data, dict)
            and set(data) == {"schema", "entrypoints", "edges"}
            and data["schema"] == SCHEMA,
            "unsupported contract",
        )
        roots, edges = data["entrypoints"], data["edges"]
        require(isinstance(roots, list) and 1 <= len(roots) <= MAX_ROOTS, "invalid entrypoints")
        require(isinstance(edges, list) and len(edges) <= MAX_EDGES, "invalid edges")
        starts = tuple(sorted(safe_path(name) for name in roots))
        require(len(set(starts)) == len(starts), "duplicate entrypoint")
        nodes = set(starts)
        graph = defaultdict(list)
        for edge in edges:
            require(isinstance(edge, list) and len(edge) == 2, "invalid dependency")
            a, b = (safe_path(name) for name in edge)
            graph[a].append(b)
            nodes.update((a, b))
        require(len(nodes) <= MAX_FILES, "too many contract paths")
        check_paths(nodes)
        require(len(traverse(starts, graph)) == len(nodes), "unreachable contract fragment")
        links = tuple(sorted((a, b) for a, targets in graph.items() for b in targets))
        require(len(set(links)) == len(links), "duplicate edge")
        return cls(starts, links)

    @property
    def pin(self) -> str:
        return fingerprint([SCHEMA, self.roots, self.edges])

    def selected(self, roots) -> Contract:
        """Only declared entrypoints may be selected, never arbitrary missing dependencies."""
        require(
            isinstance(roots, (tuple, list)) and 1 <= len(roots) <= len(self.roots),
            "invalid selection",
        )
        chosen = tuple(sorted(safe_path(root) for root in roots))
        require(
            len(chosen) == len(set(chosen)) and set(chosen) <= set(self.roots),
            "unknown or repeated entrypoint",
        )
        graph = defaultdict(list)
        for a, b in self.edges:
            graph[a].append(b)
        known = traverse(chosen, graph)
        return Contract(chosen, tuple((a, b) for a, b in self.edges if a in known))

    @property
    def required(self):
        return set(self.roots) | {name for edge in self.edges for name in edge}

    def evaluate(self, available, *, details=False) -> dict:
        reverse = defaultdict(list)
        required = self.required
        for a, b in self.edges:
            reverse[b].append(a)
        unavailable = required.difference(available)
        parent = traverse(unavailable, reverse)
        impacted = [name for name in self.roots if name in parent]
        report = {
            "contract_id": self.pin,
            "status": "incomplete" if impacted else "passed",
            "entrypoints": len(self.roots),
            "required_files": len(required),
            "unavailable": len(unavailable),
            "affected_entrypoints": len(impacted),
        }
        if details:
            # Bound human-facing output even for long shared chains.
            paths = []
            for name in impacted[:16]:
                chain = [name]
                while len(chain) < 64:
                    step = parent[chain[-1]]
                    if step is None:
                        break
                    chain.append(step)
                paths.append({"chain": chain, "truncated": parent[chain[-1]] is not None})
            report.update(
                ready_entrypoints=[name for name in self.roots if name not in parent],
                unavailable_paths=sorted(unavailable),
                witnesses=paths,
            )
        return report
