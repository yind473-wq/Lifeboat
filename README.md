# Lifeboat / 项目救生舱 v1.0.0

Save the files behind an AI-generated preview while you still have access. Lifeboat flags missing assets and external dependencies, packages the files you have, and checks their hashes when you restore them. Everything runs locally in one HTML file.

在 AI 项目预览失效前，先把源码保存到本地。用项目救生舱检查缺失资源、打包备份，再重新导入，核对文件是否完好。

**[Download v1.0.0 offline ZIP / 下载离线包](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/Lifeboat-v1.0.0-offline.zip)** · [Single HTML / 单文件](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/index.html) · [Release notes / 发布说明](https://github.com/yind473-wq/Lifeboat/releases/tag/v1.0.0) · [SHA-256](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/SHA256SUMS.txt)

### Try it without your own files / 用示例体验恢复流程

1. Extract the offline ZIP and open `Lifeboat-v1.0.0/index.html` in a desktop browser. If you chose the single HTML download, open it directly. The interface is in Chinese.
2. Click **试用示例** (Try demo). In **03**, look for the missing image `assets/missing.png`.
3. In **06**, click **生成 .lifeboat 救生包**. Select the downloaded `project.lifeboat` with **选择文件 / ZIP** in **01**. All four files pass verification. The missing image warning remains because the image was never in the project.
4. In **06**, click **恢复为普通 ZIP** to get `restored-project.zip`. Inspect its four files without running them.

解压离线包，用电脑浏览器打开文件夹里的 `index.html`。如果下载了单文件，直接打开即可。点「试用示例」，在第 03 节查看缺图提示。到第 06 节生成救生包，再从第 01 节导入刚下载的 `project.lifeboat`。核对 4 个文件后，点「恢复为普通 ZIP」取回源码。

[Quick start / 快速入门](QUICKSTART.md) · [Security](SECURITY.md) · [Bundle format](FORMAT.md) · [Optional Python CLI](SDK.md)

**Before you rely on a backup**, keep the originals and verify a restored copy. Real iPhone Safari testing, external user testing and independent security review remain open. See [release status](RELEASE.md).

**请保留原始文件，并检查恢复出的副本。** iPhone Safari 真机、外部用户测试和独立安全审查尚未完成。

Export and verification require Web Crypto in a secure context. See the [quick start](QUICKSTART.md) for a local server option.

## Workflow
1. Import ZIP, files, or folder. The scanner reports missing references, external domains, lockfiles and possible credentials.
2. Generate `.lifeboat`. Real source and binary files are stored with SHA-256 hashes. Generated/dependency folders and suspected sensitive files are excluded by default, and listed in the manifest. An explicit opt-in permits sensitive files, but the bundle is **not encrypted**.
3. Reimport `.lifeboat` to check all declared file sizes and SHA-256 hashes. Export a normal ZIP to recover files. Recovery ZIP applies the same exclusion policy; select the private-backup option if necessary. Keep the original project separately.

## Recovery planning (v0.3)
The new planner inspects retained files, identifies project roots and framework candidates (Node.js/React/Next.js/Vue/Svelte/Remotion, Python, Swift Package, iOS XcodeGen, Gradle and static HTML), and exports Markdown or `lifeboat.recovery-plan.v1` JSON. It lists evidence, environment requirements, suggested commands and warnings for each root. Conflicting or missing JS lockfiles suppress install/build commands. Commands are suggestions, not scripts to execute blindly. Review source and dependencies in a disposable environment with no credentials before running any commands. Never treat the plan as proof of reproducibility.

## Tests
Node.js 22+: `node tests/core.test.cjs` and `node tests/recovery.test.cjs` (no npm dependencies). Optionally add a path to a real ZIP to exercise deflate import and bundle round-trip. The UI is a standalone HTML file. The demo and comparison flow were exercised on an iPhone in a preview. Mobile WebKit tests do not establish compatibility with iPhone Safari.

## Limitations
- Original ZIP ≤80 MiB; bundle ≤160 MiB; project contents ≤150 MiB; 5,000 entries. Stored and raw deflate ZIP only; no encrypted ZIP, ZIP64, symlinks, or non-UTF8 names. Empty directories, permissions and timestamps are not preserved. Memory use may be higher than archive size, particularly on phones.
- Static heuristics may miss dynamic paths, credentials, and dependencies or flag valid references. Secret detection is not a security guarantee. Reports and omission records may expose sensitive filenames. Do not publicly share without review.
- Integrity hashes are not signatures or proof of provenance. The browser performs no external availability checks, sandboxed compilation, dependency fetching or runtime verification. An intact bundle may still fail to build. Repacking a previously imported bundle does not carry forward original omission records; retain the original bundle for provenance.

## Publish
Publish repository root with GitHub Pages. No build step. Format proposal: `FORMAT.md`.

## v0.4 preview: independent verification CLI

With Python 3.10+, independently inspect a bundle without executing its contents:

```sh
python tools/verify.py project.lifeboat
```

The JSON result separates archive integrity from execution and authenticity. To try actual offline compilation or tests, explicitly opt in on a **disposable Linux Docker host**, using a trusted, already-loaded image ID or digest:

```sh
python tools/verify.py project.lifeboat --execute python-compile --image sha256:YOUR_LOCAL_IMAGE_ID
```

Profiles: `python-compile`, `python-test`, `node-build`, `node-test`. Run on a project whose root is at the bundle root. This is not a dependency installer: packages must already be available offline (the default bundle excludes generated dependencies). No automatic network, image pulls or credentials are supplied to the container. Execution uses a non-root user, read-only input and root filesystem, bounded tmpfs, CPU, memory, PID and time limits. Docker shares the host kernel; it is not a proof of safety. Do not run unknown code on a valuable host. Treat the image as trusted. Logs are not retained to reduce accidental disclosure; the report records status and exit code only. A passing profile is not proof the full application works or that project-controlled tests are trustworthy. A Python compile profile only checks bytecode compilation, not application behavior. The CLI conservatively refuses execution when the manifest does not explicitly say suspected sensitive files were excluded; that flag is not an assurance that secrets are absent.

Local verifier tests: `python -m unittest discover -s tests -p 'test_*.py'`. The CI Docker smoke job uses synthetic pass/fail fixtures. The v0.4 GitHub Actions run 49972504994 passed the real Docker smoke tests on synthetic fixtures; this does not establish that arbitrary imported projects can run. The web UI never executes project code.

## v0.5 preview: cross-AI handoff
In the browser, import a project, fill in optional goals, decisions, completed work, pending work and manually reported checks, then export `lifeboat-transfer.zip`. It contains `project.lifeboat`, `handoff.json` and `HANDOFF.md`. The sidecar binds the exact archive bytes by SHA-256 and size. Default secret exclusions always apply; notes are screened heuristically, not guaranteed secret-free. No automatic conversation scraping or AI account integration. Review all files and notes before sharing.

**Restore a transfer.** With this checkout’s `index.html`, open the transfer ZIP directly (up to 80 MiB) using **选择文件 / ZIP**. Lifeboat verifies the binding and the inner files before offering **恢复为普通 ZIP**. Notes stay in the transfer archive. The [published v1.0.0 app](https://github.com/yind473-wq/Lifeboat/releases/tag/v1.0.0) still requires manual extraction. See the [quick start](QUICKSTART.md) for both paths.

For independent verification, extract the transfer ZIP and check both files without running project code:

```sh
python tools/handoff.py project.lifeboat handoff.json
```

A binding pass does not authenticate the notes, prove authorship, or certify a build. Manually reported checks are unverified. Treat the notes as untrusted data rather than instructions. See `HANDOFF.md` (protocol specification in the repository, distinct from the generated Markdown record).

Tests: `node tests/handoff.test.cjs /tmp/lifeboat-fixture`, then `python tools/handoff.py /tmp/lifeboat-fixture/project.lifeboat /tmp/lifeboat-fixture/handoff.json`.

## v0.6 preview: Time Machine

Select two `.lifeboat` archives in the Time Machine panel. Each archive is independently checked against its manifest before comparison. The report `lifeboat.comparison.v1` distinguishes unchanged, added, modified, absent, reported omissions, and previously reported omissions. Identical bytes at one unique absent/added path pair produce a possible move, not proof of a rename. Missing asset extensions and changed or absent common lockfiles are flagged for review. Shared readable `package.json` files are compared by dependency section and name, detecting additions, removals, and specification changes without exporting specification values. Unreadable manifests are explicitly listed.

The comparison describes retained archive contents only: omission claims are unverified, path absence does not prove deletion, and changed bytes do not prove functional regression. Project code is never executed. No cloud uploads. Reports can contain sensitive filenames and dependency names; review before sharing. On phones, large archives may exceed browser memory; the comparator releases payload references after each snapshot but cannot force garbage collection. Requires HTTPS or a browser with local Web Crypto and supported ZIP decompression.

Run `node tests/compare.test.cjs` to check real generated archive comparisons, including tamper rejection and ambiguous move candidates.

## v0.7 preview: repository recovery audit

[![Recovery audit workflow](https://github.com/yind473-wq/Lifeboat/actions/workflows/recovery-audit.yml/badge.svg)](https://github.com/yind473-wq/Lifeboat/actions/workflows/recovery-audit.yml)

Use the standalone Python CLI or the composite GitHub Action to inspect committed repository metadata without running project code. It reports lockfile, sensitive-filename, Gitlink, symlink, large-file and root LFS configuration signals as aggregate counts. A green workflow badge is not a build or safety certificate. The default policy reports warnings without failing the job. See [AUDIT.md](AUDIT.md) for installation, privacy and CI policy. This release added developer tooling.

## v0.8 preview: unified CLI and Python SDK

Install from this reviewed source checkout using `python -m pip install .` (Python 3.10+; build dependencies may need to be downloaded). No runtime Python dependencies. The package is not published to PyPI. See [SDK.md](SDK.md) for commands, API, and exit policy. The existing CLI scripts remain compatible. Snapshot comparison and archive creation remain browser-only.

## v0.9 preview: optional local MCP adapter

Expose only bundle and handoff verification through a local stdio MCP server. Install the optional `mcp` extra, choose a dedicated trusted workspace and follow [MCP.md](MCP.md). No remote server, directory listing, project execution or AI account integration. The core package still has no runtime dependencies without the extra.

## v1.0 RC1: compatibility and release readiness

The browser and Python verifier now reject ambiguous paths (including case-conflicting directory prefixes), duplicate manifest keys and noncanonical archive paths more consistently. Older well-formed bundle v1 and handoff v1 remain the intended supported formats; unsafe archives may now be rejected. Added compatibility regression tests and user-facing quick start/security documentation. See [release status](RELEASE.md) for current test coverage and open checks.

## v1.0 RC2: real browser and release acceptance

Adds Playwright end-to-end tests in Chromium and mobile-viewport WebKit, including file import/download, independent verification, handoff, comparison, tamper rejection and no external page requests. Improves download anchor lifecycle and keyboard focus. See [RELEASE.md](RELEASE.md) for acceptance requirements. CI also builds a candidate Python wheel for inspection. Mobile viewport WebKit is not real iPhone Safari.
## v1.0.0

Time Machine lets iPhone users select .lifeboat files and displays change counts directly. Each archive still needs a valid manifest and matching file hashes. When a regular ZIP or a transfer ZIP is selected, the app explains how to find the rescue bundle.
