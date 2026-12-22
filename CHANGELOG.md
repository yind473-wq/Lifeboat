# v1.0.0

- Allow iPhone file pickers to select .lifeboat bundles for both sides of Time Machine. Keep manifest and SHA-256 verification on both inputs.
- Explain how to select the right file when a restored ZIP or transfer ZIP is chosen.
- Show unchanged, added, modified and absent file counts above the comparison report.
- See [release status](RELEASE.md) for outstanding Safari testing, external acceptance and independent security review.

# v1.0.0rc2

- Add actual Chromium and WebKit browser UI integration tests and independent verification of browser downloads.
- Improve download anchor lifecycle and comparison control keyboard access.
- Add release acceptance checklist and CI candidate wheel artifact.

# v1.0.0rc1

- Harden path and manifest validation; reject directory case collisions and duplicate JSON keys.
- Retain legacy bundle v1 compatibility, including manifests without a display name.
- Add browser-core and Python compatibility fixtures, quick start and security documentation.
- Refresh browser version and distinguish actual synthetic Docker tests from arbitrary application verification.

# v0.9.0 preview

- Add optional local stdio MCP adapter with two read-only verification tools and explicit workspace scope.
- Add path validation and report redaction tests plus real MCP client/server smoke test.
- Fix installed CLI CI using an isolated virtual environment.

# v0.8.0 preview

- Add installable Python package, unified CLI and SDK for bundle verification, handoff verification, committed Git audit and explicit offline execution.
- Add 8 API/CLI regression tests and installed-package integration checks in CI.
- Retain existing direct scripts and versioned report schemas; no implicit project execution.

# v0.7.0 preview

- Add committed Git-tree recovery audit CLI, composite GitHub Action and JSON report artifact workflow.
- Add 11 synthetic Git-repository tests and integration instructions.
- Report counts and fixed issue codes without paths or source content; never run audited project scripts.
- Clearly distinguish heuristic findings, workflow status and actual build verification.

# v0.6.0 preview

- Add verified two-bundle comparison, omission-aware file changes, unique identical-content move candidates, asset/lockfile warnings and JS dependency declaration changes.
- Add JSON comparison export and regression tests; preserve existing bundle and handoff formats.
- Clarify that missing archive files and byte changes do not prove functional regression.

# v0.5.0 preview

- Export a portable handoff ZIP with an exact archive SHA-256 binding, structured user notes and AI-readable Markdown.
- Add independent Python handoff binding verifier, strict schema checks and cross-engine regression tests.
- Keep human assertions separate from machine verification; no project execution or conversation scraping in the browser.

# v0.4.0 preview

- Independent Python bundle verifier: checks content hashes, path safety and manifest consistency.
- Explicit offline Docker verification profiles with resource limits and separate execution status.
- Unit tests and a real Docker smoke-test workflow; the v0.4 CI smoke test passed on trusted synthetic fixtures.

# Changelog

## 0.3.0
- Added multi-root framework identification and evidence-based recovery plans.
- Added lockfile conflict handling and Markdown/JSON exports.
- Added recovery planner test suite and GitHub Actions test workflow.
- Verified existing bundle tests and real QCILens ZIP import.
- All recovery commands remain advisory; no imported project code is executed.
