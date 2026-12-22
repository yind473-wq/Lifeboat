# Lifeboat · Offline project recovery

**Can you recover the files you expect to have, even after a service closes?** Lifeboat records an independent inventory of paths, byte lengths, SHA-256 hashes and omissions. It can reconstruct those files from different backups, including renamed copies, or tell you exactly what is still missing.

For a smaller separate copy, use `lifeboat compact backup.lifeboat --expect "$PIN"` to measure the result, then add `--output smaller.lifeboat`. Only `saved` writes a new file. The reserve has its own inventory ID. Keep the original for any exact-byte handoff. The [storage study](STORAGE.md) and [raw data](../benchmarks/results/revisions.json) compare five projects across 15 public commits, without running their code.

This branch contains **1.1.0.dev0**. The [previous release](https://github.com/yind473-wq/Lifeboat/releases/tag/v1.0.0) predates multi-backup recovery. No registry account, cloud storage or AI integration is required.

## First run

Download this branch's [index.html](../index.html) as a file and open it in a modern desktop browser. If local Web Crypto is unavailable, put **only that page** in an empty directory and run `python -m http.server 8765 --bind 127.0.0.1` there. Visit <http://127.0.0.1:8765/>. Use a trusted HTTPS copy on mobile. The interface is in Chinese.

| Task | Controls | Expected outcome |
| --- | --- | --- |
| Try the built-in exercise | 多包恢复 → 开始恢复练习 → 加入第二份示例备份 | 2 of 4 files, then 4 of 4 |
| Save the recovered backup | 复核并下载恢复包 | `recovered.lifeboat` |
| Restore its retained contents | 检查与备份 → 选择文件 → 原样恢复为 ZIP | `restored-project.zip` |
| Back up a new project | 检查与备份 → 选择文件 → 保存救生包 → 下载恢复清单 → 复制编号 | Bundle, inventory, separate 64-character ID |
| Compare versions | 版本对比 → 验证并比较 | Choose two `.lifeboat` files. A restored source ZIP lacks the manifest |
| Share a few files | 只分享我选中的文件 → 只看已选 → 复核并下载所选文件 ZIP | A plain ZIP containing selected relative paths and bytes only |

Keep originals, store the ID through a separate trusted channel, and test a restore **before** access expires. An inventory has no file contents. The browser neither uploads your input nor executes the imported application. A hosted page can change, so verify a downloaded copy before using it for sensitive data.

## Run the recovery lab

Use a trusted checkout with Python ≥ 3.10. The core runtime uses the standard library. Building from source may download build dependencies. On Windows activate with `.venv\Scripts\Activate.ps1`.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps .
python -I examples/first_recovery.py --keep reading-list
lifeboat rescue reading-list/inputs/inventory.json reading-list/inputs/recent.lifeboat reading-list/inputs/older.lifeboat --details
```

An existing development wheel can be installed offline with `python -m pip install --no-index --no-deps ./lifeboat_recovery-1.1.0.dev0-py3-none-any.whl`. This is a development build. Pin the reviewed commit or wheel checksum.

The [lab](../examples/first_recovery.py) uses a four-file reading list. It removes the complete backup, finds the stylesheet under a different name, restores a plain ZIP, checks a receipt and rehearses loss of each backup. It also creates a purposely damaged synthetic ZIP. The [reference values](../FORMAT.md) allow independent implementations to compare their output.

## Before and after a loss

1. From the trusted root of a local Git checkout, run `lifeboat inventory --repo . --output ../inventory.json --details`. Review exclusions. Save the `inventory_id` independently. Only committed blobs are considered. Save any dirty work elsewhere.
2. Use `lifeboat snapshot --repo . --expect ID --output ../project.lifeboat`. Replace `ID` with the reviewed value. Use fresh output names in a trusted directory on a filesystem supporting hard links.
3. Run `lifeboat drill --repo . --against ../project.lifeboat --fail-on-omissions` to restore to a temporary ZIP and read it back against Git. Add `--contract FILE --expect-contract GRAPH_ID` to require a reviewed dependency graph. A plain round trip cannot identify files already absent from the reference.
4. Run `lifeboat rescue inventory.json first.lifeboat second.lifeboat` to plan. Writing requires full coverage, `--expect ID` and `--output recovered.lifeboat`. Keep the original inputs and JSON output to run `replay`. For ordinary ZIPs or damaged members, use the explicit `salvage` command with the trusted ID.
5. If only one component is complete, `triage` can derive a smaller inventory with both trusted IDs and an explicit entrypoint. Inspect `project_status` separately. If the full project is recoverable, `reserve` can protect whole files exposed to loss of a single logical source. Keep that reserve on a different device.

Commands emit JSON on stdout. Exit 0 means the requested policy passed, 1 means failed, incomplete or blocked, and 2 indicates invalid usage. Start with `lifeboat --help` and `lifeboat schema recovery`. The installed Python package is `lifeboat_recovery`. See [typed signatures](../tools/__init__.pyi), [CLI examples](../SDK.md), [GitHub Actions](../AUDIT.md), [read-only MCP](../MCP.md) and [machine-readable schemas](../tools/schemas).

## Evidence and limitations

The checked-in [measurements](../benchmarks/results) cover controlled losses, two public QCILens commits, an actual Vite lazy import returning HTTP 404, and a [test that rebuilds Lifeboat](../tests/self_recovery.py) after restoring from two incomplete ZIPs. The measurements describe those fixtures only.

All exports are unencrypted. Review content and filenames. Automatic screening misses some credentials. Integrity cannot authenticate the author, recover absent bytes, reconstruct remote APIs or guarantee an application will run. Code execution is a separate explicit option for disposable hosts. Device-level Safari, first-time external users and an independent security review remain open. See [security](../SECURITY.md) and [release acceptance](../RELEASE.md).
