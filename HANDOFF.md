# Lifeboat handoff protocol — draft v1

An outer ZIP produced by the browser contains three files: `project.lifeboat` (bundle v1 as specified in FORMAT.md), `handoff.json` (UTF-8 JSON), and `HANDOFF.md` (human-readable, non-authoritative projection). The browser limits the inner bundle to 80 MiB for this export. Independent verification supports up to 160 MiB.

## Opening a transfer

The 1.1 development checkout can directly open a browser transfer up to **81 MiB**. Select the ZIP on its own. Its filename can change, but keep the `.zip` extension. The extra 1 MiB accommodates the notes and ZIP headers around a full 80 MiB bundle. Ordinary ZIPs still have an 80 MiB limit.

The browser looks for the three exact names above at the ZIP root. If two or more match, it requires the complete set with no additional files. Above 80 MiB it requires all three entries before reading any payload. The two notes and the ZIP central directory each have a 256 KiB limit. ZIP comments and directory entries are disallowed in that size range. Folder imports, multiple selections and ordinary ZIPs with just one matching name keep their original layout.

The browser checks the sidecar schema and its 256 KiB limit, compares the size and SHA-256 of the exact inner bundle, then verifies every retained project file against the inner manifest. It opens only one transfer layer. Only project files enter the workspace. Notes and Markdown stay in the original ZIP and are never copied into the editor. A matching digest does not establish who wrote the notes or whether they were edited.

For the published v1.0.0 app, or if an older build rejects the ZIP at 80 MiB, [check the transfer](#diagnose-a-transfer-zip--排查迁移包问题) before extracting a copy into a new folder. Open `project.lifeboat` on its own. Opening the bundle alone only verifies its contents.

If a download tool renamed the inner bundle to `project.lifeboat.zip`, select it on its own in the development app. A root `lifeboat.json` declaring the bundle format triggers the same directory and file checks as a `.lifeboat` import. Check the inventory ID before restoring. The restored ZIP contains the original project paths without the wrapper. The usual ZIP input limits still apply. If a known bundle exceeds those limits, keep the original and rename a copy back to `.lifeboat`.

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

## Diagnose a transfer ZIP / 排查迁移包问题

From a trusted source checkout with Python 3.10+, check a browser export before restoring it. The script is included in the source tree. It requires no installation or network connection.

在可信源码目录中运行以下命令，把最后一个参数换成迁移 ZIP 的路径。无需手动解压。请保留原件，避免用失败的恢复结果覆盖现有项目。

```sh
python -I scripts/check_transfer.py lifeboat-transfer.zip
```

The JSON report gives a `next_step` and identifies which check failed. Exit code 0 requires all three checks to pass. Exit code 1 means verification did not finish successfully. A skipped check reads `not-run`.

Only a successful check reports the number of project files (`files`) and exclusions recorded in the manifest (`omitted`). An older bundle containing just a manifest can pass with exit code 0 and `"files": 0`. Keep the original and try another backup or export the project again. A zero-byte file counts as one file and can be restored.

三项校验都通过后，报告才会显示项目文件数 `files` 和清单记录的排除项数 `omitted`。旧版救生包可能只有清单，退出码为 0 但 `files` 也为 0。此时没有可恢复的项目文件，请保留原件，尝试其他备份或重新导出项目。零字节文件计为一个文件，可以原样恢复。

If the transfer contains project files but lost its extension, add `.zip` to a copy of the file, for example `backup.bin.zip`. Do not compress it again.

| Check / 检查项 | What to do on failure / 失败时的处理方法 |
| --- | --- |
| `archive` | Select the original ZIP with all three files, or download a new copy. 选择导出时的原始迁移包，确认下载完整。 |
| `binding` | Request the bundle and JSON from the same export. 请从同一次导出取回救生包和交接记录，切勿修改哈希来消除报错。 |
| `integrity` | Keep the original and try an independent backup. 保留原件，改用其他备份核对项目文件。 |

The [checker](scripts/check_transfer.py) targets the original browser format. It accepts a single-volume ZIP without a ZIP comment, up to 81 MiB including overhead, with an inner bundle up to 80 MiB and each note file up to 256 KiB. Verification uses private temporary storage and never executes the project. A pass does not authenticate the notes or guarantee that a build will work.

该脚本仅随源码提供。检查会使用临时目录，报告不显示文件路径和交接正文。如果校验通过且包含项目文件的迁移包丢失了扩展名，给副本补上 `.zip`（例如 `backup.bin.zip`），无需重新压缩。本分支可直接打开最大 81 MiB 的原始迁移包。使用已发布的 v1.0.0 或遇到旧页面的 80 MiB 限制时，将校验通过的副本解压到新文件夹，单独导入 `project.lifeboat`。校验结果无法证明说明的作者身份或项目可运行性。
