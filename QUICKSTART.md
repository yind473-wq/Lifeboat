# Quick start / 快速入门

## Try the sample / 试用内置示例

Open [index.html on GitHub](https://github.com/yind473-wq/Lifeboat/blob/main/index.html), click **Download raw file** (↓), then open the saved HTML file in a modern desktop browser. The interface is in Chinese. You can complete this exercise offline.

在电脑上打开上面的 GitHub 文件页，点右上角的下载按钮（↓），用浏览器打开下载的 `index.html`。示例只使用内置的模拟文件，全程可离线操作。

| Step / 步骤 | Button / 按钮 | What to check / 检查结果 |
| --- | --- | --- |
| 01 · Inspect | 试用示例 | Section 03 flags a missing image and an external video host. 第 03 节列出缺失的 `assets/missing.png` 和外部视频域名。 |
| 06 · Save | 生成 .lifeboat 救生包 | Save `project.lifeboat`. 确认下载完成。 |
| 01 · Verify | 选择文件 / ZIP | Select `project.lifeboat`. Section 06 confirms four matching hashes. 重新导入后，第 06 节显示 4 个归档文件 SHA-256 一致。 |
| 06 · Restore | 恢复为普通 ZIP | Open `restored-project.zip` and find `index.html`, `package.json`, `README.md` and `src/main.ts`. 解压后可查看这 4 个文件。 |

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
2. Open index.html in a supported modern browser (HTTPS is recommended).
3. Import a ZIP, inspect the findings, and export a .lifeboat bundle.
4. Optionally fill in the handoff context and export the transfer ZIP.
5. Reimport the saved bundle to verify its retained files.
6. On a computer, independently verify with the CLI (see [SDK.md](SDK.md)).

### Choose a file or folder / 选择文件或文件夹

Select a single ZIP or `.lifeboat` via **选择文件 / ZIP** to open it. Use **选择文件夹** to preserve a folder's layout, even if its only file is an archive. Lifeboat treats nested archives as whole files. Check them before sharing because the sensitive-file filter cannot inspect their contents.

要解压 ZIP 或校验救生包，请用「选择文件 / ZIP」单独打开它。用「选择文件夹」时，即使文件夹中只有一个归档，也会保留其原始路径和内容。嵌套归档内的敏感文件不会被自动排除，分享前请单独检查。

### Compare versions / 比较版本

To compare AI edits, save a bundle before and after the edit. Select both
bundles in Time Machine. A missing path is not proof of deletion, and a
changed hash is not proof of a functional regression.

## 手机用户

先将项目 ZIP 保存到「文件」App，再在浏览器中打开 Lifeboat，选择 ZIP。
先点「试用示例」了解流程。生成救生包后，请确认浏览器下载已完成并能再次
导入。跨 AI 迁移包需要先解压外层 ZIP，再把项目和交接说明交给新 AI。
没有原始项目文件时，工具无法从已失效账号中找回数据。
目前尚未完成 iPhone Safari 真机验证，大文件也可能超过手机内存限制。

## What to expect

File hashes verify consistency, not authorship. Recovery plans are advice,
not build results. No AI account integration, automatic cloud recovery,
dependency fetching or guaranteed project restoration is provided.
