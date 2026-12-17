# Lifeboat bundle format — v1 release candidate specification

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

Each declared file must exist exactly once and its raw bytes must match the length and lowercase hexadecimal SHA-256 digest. Reject undeclared payloads, duplicate paths, traversal, symlinks, absolute paths, unsupported compression and CRC failures. The manifest itself is not signed; an attacker who changes files and rewrites their hashes can create an internally consistent archive. Omitted records are informational, not verified content. This is a project-specific candidate specification, not an adopted industry standard. Treat all restored code as untrusted.

## Reader compatibility and limits

Required fields: `schema`, `files`, `omitted`; `name` is an optional display string for legacy compatibility. Other metadata is informational. Execution is blocked by the independent verifier unless `sensitiveFilesIncluded` is explicitly false; this flag does not prove secrets are absent. Manifest JSON must be UTF-8 without BOM or duplicate keys. A file row requires a canonical relative path, nonnegative integer byte count and lowercase 64-character hexadecimal SHA-256 string.

Paths use `/` separators, with no empty, dot or parent segments, backslashes, colons, ASCII control characters or leading BOM. Full ZIP entry names are at most 4096 UTF-8 bytes. File/directory conflicts and case-conflicting path prefixes are rejected using conservative Unicode case comparison; implementations/platforms can differ in Unicode tables. No explicit directory entries in `.lifeboat` bundles. Original ZIP imports may contain directory entries. Readers may be stricter for safety; this is not a guarantee of portability to all operating systems. Existing well-formed v1 archives are intended to remain readable, but ambiguous or unsafe older inputs may now fail.

Maximum archive 160 MiB, retained payload 150 MiB, manifest 8 MiB, 5,000 payload files. Only stored or raw deflate entries; no encryption, symlinks, ZIP64 or split archives. Writers should use stored entries for interoperability. Do not treat a valid manifest or its hashes as authentication.
