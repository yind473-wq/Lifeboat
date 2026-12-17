# v0.4.0 preview

- Independent Python bundle verifier: checks content hashes, path safety and manifest consistency.
- Explicit offline Docker verification profiles with resource limits and separate execution status.
- Unit tests and a real Docker smoke-test workflow; container execution still pending verification.

# Changelog

## 0.3.0
- Added multi-root framework identification and evidence-based recovery plans.
- Added lockfile conflict handling and Markdown/JSON exports.
- Added recovery planner test suite and GitHub Actions test workflow.
- Verified existing bundle tests and real QCILens ZIP import.
- All recovery commands remain advisory; no imported project code is executed.
