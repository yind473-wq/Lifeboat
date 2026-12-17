# GitHub recovery audit (v0.7 preview)

Lifeboat inspects a committed Git tree without running its application or
installing dependencies. It reports lockfile signals, possible sensitive
filenames (not secret contents), Gitlinks, symlinks, large files and a root LFS
configuration signal. JSON includes counts and fixed issue codes, not paths,
package names or source content. Attention is a warning; clear is not a
security certificate. Builds are always marked not-run.

## Local CLI

Requires Python 3.10+ and Git. From a trusted copy of Lifeboat:

    python3 -I tools/audit.py --repo /path/to/checkout --output audit.json

Use --fail-on warnings to make warning findings nonzero. Blocked audits always
return nonzero. Use a disposable environment for untrusted repositories;
the local Git installation and configuration must be trusted.

## GitHub Actions

Replace REVIEWED_SHA with the full commit SHA of a reviewed Lifeboat version
that includes action.yml. Pinning the action is recommended; do not execute
tools from an untrusted PR. Use a read-only token and do not use
pull_request_target with untrusted code.

    name: Project recovery audit
    on: [push, pull_request]
    permissions:
      contents: read
    jobs:
      audit:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v4
            with:
              persist-credentials: false
          - uses: yind473-wq/Lifeboat@REVIEWED_SHA
            id: audit
          - uses: actions/upload-artifact@v4
            if: always()
            with:
              name: lifeboat-recovery-audit
              path: ${{ steps.audit.outputs.report }}

The action expects the project at GITHUB_WORKSPACE and needs Python 3 and Git.
Set input fail-on to warnings if you explicitly want to gate CI on heuristics.
The default only fails when audit execution is blocked.

## Badge

After adding .github/workflows/recovery-audit.yml use its native Actions badge:

    [![Recovery audit workflow](https://github.com/OWNER/REPO/actions/workflows/recovery-audit.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/recovery-audit.yml)

Replace OWNER/REPO. A green badge means the workflow passed its configured
exit policy, not that the application builds or that there are no warnings.

## Scope

No traversal of submodules, LFS retrieval, external asset checks, secret
content scanning, untracked changes or runtime checks. Lockfiles are detected
at the closest same or ancestor directory; content and workspace membership
are not validated. Only the root .gitattributes LFS signal is checked.
