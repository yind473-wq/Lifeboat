# Lifeboat / 项目救生舱 v0.3.0

Local-first project recovery audit and portable project bundle. Open `index.html` in a modern browser or publish it using GitHub Pages (HTTPS). No runtime dependencies, backend, external requests, or project execution. SHA-256 export/verification requires Web Crypto in a secure context.

## Workflow
1. Import ZIP, files, or folder. The scanner reports missing references, external domains, lockfiles and possible credentials.
2. Generate `.lifeboat`. Real source and binary files are stored with SHA-256 hashes. Generated/dependency folders and suspected sensitive files are excluded by default, and listed in the manifest. An explicit opt-in permits sensitive files, but the bundle is **not encrypted**.
3. Reimport `.lifeboat` to check all declared file sizes and SHA-256 hashes. Export a normal ZIP to recover files. Recovery ZIP applies the same exclusion policy; select the private-backup option if necessary. Keep the original project separately.

## Recovery planning (v0.3)
The new planner inspects retained files, identifies project roots and framework candidates (Node.js/React/Next.js/Vue/Svelte/Remotion, Python, Swift Package, iOS XcodeGen, Gradle and static HTML), and exports Markdown or `lifeboat.recovery-plan.v1` JSON. It lists evidence, environment requirements, suggested commands and warnings for each root. Conflicting or missing JS lockfiles suppress install/build commands. Commands are suggestions, not scripts to execute blindly. Review source and dependencies in a disposable environment with no credentials before running any commands. Never treat the plan as proof of reproducibility.

## Tests
Node.js 22+: `node tests/core.test.cjs` and `node tests/recovery.test.cjs` (no npm dependencies). Optionally add a path to a real ZIP to exercise deflate import and bundle round-trip. The UI is a standalone HTML file. Chromium mobile viewport demo, JSON download and real ZIP import were exercised; iPhone/Safari and hosted HTTPS behavior have not been tested.

## Limitations
- Original ZIP ≤80 MiB; bundle ≤160 MiB; project contents ≤150 MiB; 5,000 entries. Stored and raw deflate ZIP only; no encrypted ZIP, ZIP64, symlinks, or non-UTF8 names. Empty directories, permissions and timestamps are not preserved. Memory use may be higher than archive size, particularly on phones.
- Static heuristics may miss dynamic paths, credentials, and dependencies or flag valid references. Secret detection is not a security guarantee. Reports and omission records may expose sensitive filenames. Do not publicly share without review.
- Integrity hashes are not signatures or proof of provenance. No external availability checks, sandboxed compilation, dependency fetching or runtime verification. An intact bundle may still fail to build. Repacking a previously imported bundle does not carry forward original omission records; retain the original bundle for provenance.

## Publish
Publish repository root with GitHub Pages. No build step. Format proposal: `FORMAT.md`.
