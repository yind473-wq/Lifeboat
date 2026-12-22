# Quick start / 快速入门

## Open Lifeboat / 打开救生舱

Extract the [v1.0.0 offline ZIP](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/Lifeboat-v1.0.0-offline.zip) and open `Lifeboat-v1.0.0/index.html` in a desktop browser. Alternatively, [download just index.html](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/index.html) and open it directly. No installation or account is required.

如果已解压离线包，直接用电脑浏览器打开 `Lifeboat-v1.0.0` 文件夹中的 `index.html`，无需再次下载。也可以只下载上面的单文件。打开应用后，「选择文件 / ZIP」用于导入自己的项目或救生包。请把应用和要恢复的项目放在不同的文件夹里。

**Optional download check / 可选的下载校验**

Run the command for your system in the download folder, substituting the ZIP filename if needed. Compare the result with the matching filename in [SHA256SUMS.txt](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/SHA256SUMS.txt). This detects changed bytes. A checksum from the same release cannot establish authorship.

在下载目录中计算文件的 SHA-256，与校验清单中同名文件的值核对。若下载的是离线包，请把下面的 `index.html` 换成 `Lifeboat-v1.0.0-offline.zip`。文件哈希可检查内容是否一致，无法证明作者身份。

| System / 系统 | Command / 命令 |
| --- | --- |
| Windows PowerShell | `Get-FileHash .\index.html -Algorithm SHA256` |
| macOS | `shasum -a 256 index.html` |
| Linux | `sha256sum index.html` |

## Try the sample / 试用内置示例

The interface is in Chinese. You can complete this exercise offline with the built-in project. 示例使用内置的模拟项目，可以全程离线操作。

| Step / 步骤 | Button / 按钮 | What to check / 检查结果 |
| --- | --- | --- |
| 01 · Inspect | 试用示例 | Section 03 flags a missing image and an external video host. 第 03 节列出缺失的 `assets/missing.png` 和外部视频域名。 |
| 06 · Save | 生成 .lifeboat 救生包 | Save `project.lifeboat`. 确认下载完成。 |
| 01 · Verify | 选择文件 / ZIP | Select `project.lifeboat`. Section 06 confirms four matching hashes. 重新导入后，第 06 节显示 4 个归档文件 SHA-256 一致。 |
| 06 · Restore | 恢复为普通 ZIP | Open `restored-project.zip` and find `index.html`, `package.json`, `README.md` and `src/main.ts`. 解压后可查看这 4 个文件。 |

Keep the restored files separate. The restored `index.html` belongs to the example project. Reopen the app from your original download.

恢复出的 `index.html` 属于示例项目。下次使用救生舱时，请打开最初下载的应用文件。

The image warning remains after verification. The bundle preserves the files you supplied. It cannot recreate a missing image or fetch a remote video.

校验通过后仍会看到缺图提示。救生包保留了原有文件，无法补回原本就缺失的图片，也不会下载外部视频。

### If local files are restricted / 浏览器限制本地文件时

If your desktop browser blocks local HTML or Web Crypto, place **only the downloaded Lifeboat index.html** in an empty folder. In that folder run the following with Python 3, visit <http://127.0.0.1:8765/> and press Ctrl+C when finished.

如果浏览器无法直接打开本地页面或计算哈希，把下载的救生舱 `index.html` 单独放入空文件夹。在该目录运行以下命令，用浏览器访问上面的本机地址，用完按 Ctrl+C 停止。请将自己的项目文件放在此目录之外。

```sh
python -m http.server 8765 --bind 127.0.0.1
```

## Save before your AI account or preview becomes unavailable

1. Download the project's original files and keep a separate backup.
2. Open Lifeboat’s own `index.html` in a supported modern browser.
3. Import a ZIP, inspect the findings, and export a .lifeboat bundle.
4. Optionally fill in the handoff context and export the transfer ZIP.
5. Reimport the saved bundle to verify its retained files.
6. Optionally verify the bundle independently with Python 3.10+ and the [separate CLI wheel](https://github.com/yind473-wq/Lifeboat/releases/download/v1.0.0/lifeboat_recovery-1.0.0-py3-none-any.whl). See [SDK.md](SDK.md) for the offline installation steps.

### Choose a file or folder / 选择文件或文件夹

Select a single ZIP or `.lifeboat` via **选择文件 / ZIP** to open it. Use **选择文件夹** to preserve a folder's layout, even if its only file is an archive. Lifeboat treats nested archives as whole files. Check them before sharing because the sensitive-file filter cannot inspect their contents.

要解压 ZIP 或校验救生包，请用「选择文件 / ZIP」单独打开它。用「选择文件夹」时，即使文件夹中只有一个归档，也会保留其原始路径和内容。嵌套归档内的敏感文件不会被自动排除，分享前请单独检查。

### Review exclusions / 检查排除项

In sections **05** and **06**, expand **查看排除的文件和原因** to review skipped paths before downloading. If no files remain, Lifeboat disables that archive's download. Check that you selected the source project and keep the original files.

The private option in **06** includes potentially sensitive files and unscanned text in the unencrypted bundle or restored ZIP. Generated and dependency folders stay excluded. The transfer ZIP in **05** always uses the default exclusions. Bundle manifests can still reveal omitted filenames.

在第 **05** 和 **06** 节展开「查看排除的文件和原因」，下载前先核对清单。如果没有可保留的文件，对应的导出按钮会停用。请确认选中了项目源码，并另存原始文件。

第 **06** 节的私人备份选项会把疑似敏感文件和未扫描的文本放入未加密的救生包或普通 ZIP。生成目录和依赖目录仍会排除。第 **05** 节的迁移包始终使用默认排除规则。分享前请留意，救生包清单会记录被排除的文件名。

### Restore a transfer ZIP / 从迁移包恢复项目

- **Published v1.0.0 or an outer ZIP over 80 MiB** — Extract `lifeboat-transfer.zip`. To check that the notes refer to this exact bundle, run `lifeboat handoff project.lifeboat handoff.json` with the [CLI](SDK.md) in the extracted folder. Open `project.lifeboat` in section **01**. Opening the bundle alone skips the handoff check.
- **Source checkout** — Select a transfer ZIP up to 80 MiB on its own in **01**. Wait for **迁移包校验完成**, then use **恢复为普通 ZIP** in **06**. This checks both the handoff binding and the files in the inner bundle. Keep the original ZIP to review the notes separately.

**已发布的 v1.0.0 版，或外层 ZIP 超过 80 MiB 时**，请先解压迁移包。要核对交接记录与救生包是否匹配，可在解压目录中用命令行工具运行上面的命令。然后在第 01 节选择 `project.lifeboat`。单独导入救生包只校验包内文件。

**使用源码版时**，可在第 01 节单独选择不超过 80 MiB 的迁移 ZIP。看到「迁移包校验完成」后，到第 06 节点「恢复为普通 ZIP」。交接说明留在原迁移包里，不会自动填入编辑区。校验无法证明说明的作者身份或内容真实性。

### Compare versions / 比较版本

To compare AI edits, save a bundle before and after the edit. Select both
bundles in Time Machine. A missing path is not proof of deletion, and a
changed hash is not proof of a functional regression.

In section **08**, select the .lifeboat files created in **06**. Extract a transfer ZIP first and choose the project.lifeboat inside. The restored source ZIP has no bundle manifest.

在第 **08** 节，旧版和新版都要选择第 **06** 节生成的 `project.lifeboat`。跨 AI 迁移包需要先解压。普通源码包 `restored-project.zip` 缺少救生包清单，无法参与比较。用同一个示例救生包试两次，应看到 4 个文件未改变。

## 手机用户

先将项目 ZIP 保存到「文件」App，再在浏览器中打开 Lifeboat，选择 ZIP。
先点「试用示例」了解流程。生成救生包后，请确认浏览器下载已完成并能再次
导入。分享迁移包前，请先解压并检查项目文件和交接说明。
没有原始项目文件时，工具无法从已失效账号中找回数据。
目前尚未完成 iPhone Safari 真机验证，大文件也可能超过手机内存限制。

## What to expect

File hashes verify consistency, not authorship. Recovery plans are advice,
not build results. No AI account integration, automatic cloud recovery,
dependency fetching or guaranteed project restoration is provided.
