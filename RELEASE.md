# Release acceptance

## v1.0.0 verification scope

This GitHub release proceeds with open acceptance items. An iPhone user tested the built-in sample in Edge and successfully compared the same four-file bundle in a preview with the updated file picker. That comparison does not cover real iPhone Safari, every iOS browser or large projects.

Real-device Safari testing, external user acceptance and independent security review remain outstanding. GitHub Pages is not configured for this repository. Keep originals and validate restored copies before relying on them.

## Acceptance checklist

Retain the following checks for release reviews, including follow-up on the open items above:

- Confirm core CI (Node archive/recovery/comparison/compatibility, Python
  regression suite, installed CLI, real MCP session, Docker synthetic smoke).
- Confirm the committed Git recovery audit workflow and report artifact.
- Confirm the new Chromium and WebKit browser end-to-end workflows, which
  test real file import and downloads with synthetic source files.
- Test a real iPhone Safari device: ZIP selection, demo, export to Files,
  reimport, transfer download and comparison. A mobile WebKit viewport is
  not an iPhone or proof of iOS download compatibility.
- Test with a real project and an external user; note omissions and limits.
- Obtain an independent security review before calling the tool stable.
- Verify the hosted GitHub Pages URL rather than assuming it is deployed.
- Review the exact commit, package metadata, license and version. Publish
  a GitHub prerelease only after the candidate tests pass. Publish to PyPI
  only under an authorized account after checking package-name availability.

## Release artifacts

The tagged source and offline package are available from [GitHub Releases](https://github.com/yind473-wq/Lifeboat/releases/tag/v1.0.0).
For a Python wheel, use a trusted checkout and virtual environment:

    python -m pip wheel --no-deps . -w dist

Installing the package does not install MCP by default. A release tag,
registry publication and Pages deployment are separate operations; a commit
to main alone does not establish any of them.

## Browser tests

Install Playwright in a development virtual environment, then install the
Chromium and WebKit browser binaries and OS dependencies:

    python -m pip install 'playwright>=1.51,<2'
    python -m playwright install --with-deps chromium webkit
    python tests/browser_e2e.py --engine chromium
    python tests/browser_e2e.py --engine webkit

Each engine first opens a standalone copy of `index.html` in an empty folder via
`file://`. The test blocks and records HTTP and HTTPS requests from the start.
It saves, verifies, reimports and restores the built-in demo. Chromium also runs
in offline mode. Playwright's WebKit offline emulation blocks local file reads,
so WebKit uses request blocking alone.

The full suite then serves the HTML on a temporary loopback HTTP server.
It imports synthetic ZIPs, independently verifies actual downloads using the
Python tools, checks default secret exclusion, compares versions and rejects
tampered files. External page requests are blocked and counted. The browser
test dependency is separate from runtime dependencies; browser versions are
not pinned yet. This is not a complete security or cross-platform test.
