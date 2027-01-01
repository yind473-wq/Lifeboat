# Lifeboat interchange formats

This repository owns the versioned formats below. Compatibility depends on the `schema` field, independently of the application version. The [handoff format](HANDOFF.md) binds the **exact archive bytes**. Recovery IDs below bind **logical content**, allowing safe repacking without needing identical ZIP timestamps.

## Bundle v1

`.lifeboat` is a single-volume ZIP. Its root holds `lifeboat.json` and exactly one `project/<path>` entry per retained file. Default exporters write stored entries with CRC32. The optional `compact` operation chooses between stored and raw DEFLATE independently for each member, including `lifeboat.json`. It preserves all original member bytes. Archive comments, timestamps, extra fields and container identity are outside this guarantee. A minimal interoperable example has one empty file and one excluded path.

```json
{
  "schema": "lifeboat.bundle.v1",
  "name": "Example",
  "sensitiveFilesIncluded": false,
  "files": [
    {"path": "empty.txt", "bytes": 0, "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}
  ],
  "omitted": [
    {"path": ".env", "bytes": 42, "reason": "potentially-sensitive-or-unscanned-text"}
  ]
}
```

Legacy verification requires `schema`, `files` and `omitted`. Optional `name` is a display string. Producers may include `createdAt` and `verification`. Treat these and omission claims as untrusted metadata. Verify length, CRC and lowercase hexadecimal SHA-256 over the raw uncompressed bytes of **every** declared member. Reject undeclared entries. A missing or non-false private flag blocks execution. The flag cannot establish absence of credentials.

An old archive may verify even if it has no retained files or uses free-form omission metadata. Creating an inventory or using it as a strict recovery source also requires the stricter profile below. In explicit salvage mode the directory still must pass structural checks. Readable candidate members are checked against an externally pinned inventory, ignoring any inner manifest as evidence. A salvaged input always has `source_integrity=not-established`.

## Names, encoding and bounds

- Use UTF-8 JSON without BOM, duplicate keys or non-JSON constants. Use decimal integers for lengths and actual booleans for flags. Emit plain scalar Unicode strings. Avoid numeric exponents and fractions in integer fields. Implementations can reject ambiguous or excessively deep documents.
- Use case-preserving relative paths separated by `/`. Empty, dot, parent, drive, backslash, colon, leading BOM and ASCII C0 control characters are forbidden. Each full ZIP path, including `project/`, may use up to 4,096 UTF-8 bytes and 128 segments. Check both file-versus-directory and case conflicts at every prefix. The comparison key per segment is NFC, then Unicode upper, then lower. Original names remain unchanged. Unicode versions and filesystem rules differ. Successful verification cannot guarantee extraction on every host.
- Require conventional ZIP central and local records, matching names, flags and methods, non-overlapping ranges, and matching lengths and CRCs or a valid streaming data descriptor. Use UTF-8 flag bit 11 for non-ASCII names. Only stored and raw DEFLATE data are supported. No ZIP64, encryption, symlinks, special files, split archives or explicit directory entries in bundles. Ordinary input ZIPs may include directory records.
- Limit one archive to 160 MiB, project data to 150 MiB and 5,000 files, a central directory or manifest to 8 MiB, and central records to 5,001 including metadata. Ordinary browser import uses 80 MiB and 5,000 entries. Recovery accepts 1–8 sources with at most 320 MiB archive bytes and 300 MiB declared payload in total. Duplicate inputs still consume these budgets. Reserve creation accepts 1–7 source bundles and includes the output in the budgets.
- A [browser transfer](HANDOFF.md#opening-a-transfer) may occupy up to 81 MiB including ZIP overhead. Above 80 MiB, require exactly three entries, an inner bundle up to 80 MiB, two note files up to 256 KiB each, a central directory up to 256 KiB and no ZIP comment.
- The canonical recovery contract is bounded to 1 MiB on disk, 256 entrypoints, 5,000 paths and 10,000 edges. An independent inventory is bounded to 8 MiB. Handoff sidecars are bounded to 256 KiB. The Python replay reader limits a completed receipt to 24 MiB.

## Independent inventory and contract

[Inventory v1](tools/schemas/inventory.v1.json) has exactly `schema="lifeboat.inventory.v1"`, `sensitiveFilesIncluded`, `files` and `omitted`. Use the same three fields per row as in the example. Require 1–5,000 retained files, 0–5,000 omissions and distinct safe paths across both sets. Omission reasons match `[a-z0-9-]{1,64}`. Omitted sizes are between 0 and 2⁵³−1. Omitted files have no asserted hash.

[Contract v1](tools/schemas/contract.v1.json) has exactly `schema="lifeboat.contract.v1"`, `entrypoints` and `edges`. Each edge is `[consumer, dependency]`. Every node must be reachable from at least one entrypoint. Cycles and shared dependencies are allowed. Duplicate roots, duplicate edges, wildcards as expansion rules, plugin code, implicit directories and executable commands are outside the contract. See [the graph adapter](tools/vite.py) and [working examples](examples).

## Reproducible identifiers

Let `H(x)` denote lowercase hexadecimal SHA-256 of UTF-8 encoded compact JSON for an array. No spaces, BOM or trailing newline. Use the same string escaping as `JSON.stringify` for well-formed Unicode and never normalize payload strings. The canonical arrays contain only arrays, Unicode strings, booleans, nonnegative safe integers and nulls. Sort strings by Unicode scalar value, equivalently UTF-8 byte order. JavaScript's default UTF-16 sort can differ. Sort rows by path, edges lexicographically by both fields. The on-disk JSON object's ordering plays no part.

```text
F = sorted [[path, bytes, sha256], ...]
O = sorted [[path, bytes, reason], ...]
files_id     = H(["lifeboat.files.v1", F])
inventory_id = H(["lifeboat.inventory.v1", sensitiveFilesIncluded, F, O])
contract_id  = H(["lifeboat.contract.v1", sortedEntryPoints, sortedEdges])
plan_id      = H(["lifeboat.plan.v1", inventory_id, sortedDistinctSourceIds, mapping])
derivation_id = H(["lifeboat.scope.v1", parentInventoryId, fullContractId,
                   sortedSelectedEntryPoints, childInventoryId])
```

Source IDs are `files_id` values. For salvage, only the independently matched candidate rows enter a source ID. Each mapping row is `[targetPath, selectedSourceId, selectedSourcePath]` in target order, with two nulls if unavailable. Include all distinct source IDs, including unused ones. The plan ID identifies a mapping. It does not commit to all report counters, transport bytes or every unreadable input. To validate a receipt, replay its complete contents with the original inputs and recovered output.

A scope uses the transitive closure of explicitly selected roots. Preserve existing omissions and add `outside-selected-scope` for every retained parent path outside the closure. The derivation record binds the parent and graph even when two different derivations yield the same child ID. Preserve the record separately. A child inventory is sufficient to recover its selected files and cannot certify the rest.

## Conformance and evidence

The [installed exercise](examples/first_recovery.py) generates these reproducible values from the four committed reading-list files.

| Identifier | Value |
| --- | --- |
| Inventory | `00cb12737f3a71376a6f19e45d7aa86aa1d57d93d934709040bb44a314fa3fb0` |
| Contract | `45ecc64ff75fe35aae48ebcc12b6906491408f544bdbc105e900eb070e539306` |
| Strict plan with both sources | `bcc2a214d5ae5547b1b55fd4b75a731055c4e480bc789e62d3e856fdff650874` |

The CLI exposes [seven schemas](tools/schemas) via `lifeboat schema NAME`. Validate report schema and status, then use the independent readers for cross-field, byte-level and path checks. Unknown schema versions should stop automatic recovery. The [planner](docs/ARCHITECTURE.md) defines selection and loss semantics. All of these identifiers can be recomputed by anyone. Keep trusted references outside the input set. A reproducible claim supplies neither a signature nor evidence of correct execution.
