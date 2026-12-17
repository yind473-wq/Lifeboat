# Lifeboat bundle format — draft v1

A `.lifeboat` is a conventional single-volume ZIP with `lifeboat.json` at the root and each retained file at `project/<path>`. Export uses uncompressed ZIP entries with CRC32. The manifest is UTF-8 JSON:

```json
{
  "schema": "lifeboat.bundle.v1",
  "name": "example",
  "createdAt": "2026-12-17T00:00:00.000Z",
  "sensitiveFilesIncluded": false,
  "verification": "sha256-content-only; not signed; not build-tested",
  "files": [{"path": "empty.txt", "bytes": 0, "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}],
  "omitted": [{"path": ".env", "bytes": 42, "reason": "potentially-sensitive-or-unscanned-text"}]
}
```

Each declared file must exist exactly once and its raw bytes must match the length and lowercase hexadecimal SHA-256 digest. Reject undeclared payloads, duplicate paths, traversal, symlinks, absolute paths, unsupported compression and CRC failures. The manifest itself is not signed; an attacker who changes files and rewrites their hashes can create an internally consistent archive. Omitted records are informational, not verified content. This is a project-specific draft, not an adopted industry standard. Treat all restored code as untrusted.
