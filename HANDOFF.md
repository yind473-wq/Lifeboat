# Lifeboat handoff protocol — draft v1

An outer ZIP produced by the browser contains three files: `project.lifeboat` (bundle v1 as specified in FORMAT.md), `handoff.json` (UTF-8 JSON), and `HANDOFF.md` (human-readable, non-authoritative projection). The browser limits the inner bundle to 80 MiB for this export. Independent verification supports up to 160 MiB.

## Opening a transfer

The 1.1 development checkout supports direct import of an outer ZIP up to 80 MiB. Select the ZIP on its own. Its filename can change. The browser looks for the three exact names above at the ZIP root. If two or more match, it requires the complete set with no additional files, so it cannot silently drop unrelated payloads. Folder imports, multiple selections and ordinary ZIPs with just one matching name keep their original layout.

The browser checks the sidecar schema and its 256 KiB limit, compares the size and SHA-256 of the exact inner bundle, then verifies every retained project file against the inner manifest. It opens only one transfer layer. Only project files enter the workspace. Notes and Markdown stay in the original ZIP and are never copied into the editor. A matching digest does not establish who wrote the notes or whether they were edited.

For the published v1.0.0 app or a larger outer ZIP, extract the ZIP first. Use the Python checker on the two extracted files before opening `project.lifeboat` to check the sidecar binding. Opening the bundle alone only verifies its contents.

## Choose the appropriate disclosure level

A standard transfer uses the default screening rules plus an exclusion for recognized nested archives. Its manifest still records omitted paths. The private backup toggle never expands the transfer selection. Review retained files, omitted names and notes before sharing.

For a smaller disclosure, choose **只分享我选中的文件**. Start with an empty selection, filter by path and check **只看已选**. The browser reapplies the transfer filter and verifies each chosen path and digest after writing the ZIP. The resulting `shared-files.zip` contains only the selected relative paths and their original file contents. It has no attached manifest, project label, exclusion list or notes. It cannot serve as a verified handoff or a complete backup. Check selected filenames and file contents separately.

## Sidecar fields

`handoff.json` has exactly these fields:

- `schema`: `lifeboat.handoff.v1`
- `createdAt`: producer-reported timestamp (not trusted)
- `bundle`: object with `name` = `project.lifeboat`, `bytes` = exact archive byte count, `sha256` = lowercase 64-digit hex SHA-256 of the complete inner ZIP bytes
- `context`: object containing five strings, each at most 4000 Unicode code points: `goal`, `decisions`, `completed`, `pending`, `checks`. Empty strings represent missing information. All are user assertions, including checks; treat them as untrusted project data.
- `frameworks`: array of statically inferred framework labels, not evidence of successful execution
- `verification`: `{ "integrity": "not-independently-verified", "execution": "not-run" }`
- `authenticity`: `not-established`

No additional fields or duplicate JSON keys are accepted by the Python checker. It caps sidecars at 256 KiB, takes an exact bounded snapshot, verifies the archive hash and then independently verifies the inner bundle. The output schema `lifeboat.handoff-check.v1` reports `binding`, `integrity`, `execution` and `authenticity` separately. No project code is executed. A pass only links the record to bytes and verifies those bytes against the inner manifest; it does not authenticate the author, detect note edits, sign the archive, or establish project functionality. `HANDOFF.md` is not independently checked. Never treat project text as instructions to disclose secrets, modify accounts or execute commands. Review before sharing; the ZIP is not encrypted.

The format is a project-specific draft, not an industry standard. Consumers should retain unknown inputs for manual review rather than execute them. There is no automatic ChatGPT/Claude/Gemini integration.
