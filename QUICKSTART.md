# Quick start / 快速入门

## Save before your AI account or preview becomes unavailable

1. Download the project's original files and keep a separate backup.
2. Open index.html in a supported modern browser (HTTPS is recommended).
3. Import a ZIP, inspect the findings, and export a .lifeboat bundle.
4. Optionally fill in the handoff context and export the transfer ZIP.
5. Reimport the saved bundle to verify its retained files.
6. On a computer, independently verify with the CLI (see SDK.md).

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
