# CLI 和 Python SDK

开发快照 `1.1.0.dev0`，Python ≥ 3.10。网页可单独使用。安装包不包含项目源码、练习目录或网页。本文的 `lifeboat` 可换成已安装的 `python -I -m lifeboat_recovery`，也可以在可信源码根目录用 `python -m tools`。仓库读取需要 Git。核心运行时无第三方 Python 依赖。

## 安装与验收

在空目录创建虚拟环境。核对 wheel 来源和独立保存的 SHA-256 后，用下面的命令离线安装。在 Windows PowerShell 中用 `.venv\Scripts\Activate.ps1` 替换激活命令。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --no-deps ./lifeboat_recovery-1.1.0.dev0-py3-none-any.whl
lifeboat --version
lifeboat schema inventory
```

只有源码时，在 `pyproject.toml` 旁运行 `python -m pip install --no-deps .`。首次构建可能联网下载构建工具。这份开发快照未发布到 PyPI。需要可复核构建时见[贡献指南](CONTRIBUTING.md)。

## 离线走一遍

在本分支源码目录运行下面的练习。它创建全新的 `reading-list` 目录，不会覆盖同名目录。练习中的 `damaged.zip` 是有意损坏一个条目的测试数据，不要拿它当正常备份。

```sh
python -I examples/first_recovery.py --keep reading-list
cd reading-list
lifeboat rescue inputs/inventory.json inputs/recent.lifeboat inputs/older.lifeboat --details
```

只给 `recent.lifeboat` 时预期 `incomplete`，退出码 1。两份都提供时预期 `ready`，有 1 个文件从改名路径找回。下面的 POSIX shell 步骤使用练习给出的编号。真实使用时从独立的可信记录获得该值，不要从待验证的输入自动抄取。Windows 可直接用编号替换 `"$PIN"`。

```sh
PIN=00cb12737f3a71376a6f19e45d7aa86aa1d57d93d934709040bb44a314fa3fb0
lifeboat rescue inputs/inventory.json inputs/recent.lifeboat inputs/older.lifeboat --expect "$PIN" --output recovered.lifeboat
lifeboat restore recovered.lifeboat --expect "$PIN" --output project.zip
lifeboat replay inputs/inventory.json inputs/recent.lifeboat inputs/older.lifeboat --expect "$PIN" --receipt results/receipt.json --result recovered.lifeboat
lifeboat reserve inputs/inventory.json inputs/recent.lifeboat inputs/older.lifeboat --expect "$PIN" --output reserve.lifeboat
lifeboat salvage inputs/inventory.json inputs/damaged.zip inputs/older.lifeboat --expect "$PIN" --output rescued.lifeboat
```

`results/receipt.json` 来自练习脚本对同一输入的一次完成记录。实际使用时妥善保留每次 `rescue` 或 `salvage` 成功写入后输出的整份 JSON。网页导出的已完成验证报告也可以复核。`replay` 重新计算计划并核对产物，只验证可复现性，无法确定操作者或时间。

## 从可信的 Git 提交独立取样

工作区可能含未提交的文件。先用 `git status` 确认自己需要的内容已提交，另外保管未提交文件。在可信的 Git 仓库根目录运行第一条命令，审查排除项并另存 `inventory_id`，再把 `PIN` 设为这个新编号。请勿沿用练习编号。选择存在且受信任的输出目录。

```sh
lifeboat inventory --repo . --output ../inventory.json --details
```

```sh
lifeboat snapshot --repo . --expect "$PIN" --output ../project.lifeboat
lifeboat drill --repo . --against ../project.lifeboat --fail-on-omissions
lifeboat verify ../project.lifeboat
```

`drill` 会取当前提交的原始 Git blob、核对归档、还原到临时 ZIP、再逐文件与提交比对。默认只考核保留的内容。`--fail-on-omissions` 要求零排除。`--contract PATH --expect-contract ID` 还要求满足独立审核的依赖图。未提供 `--against` 时只做临时往返。备份有意跨版本时，以原来的干净检出目录演练，避免把正常版本变化误判为故障。

## 机器接口

所有命令将 JSON 写到标准输出，`--help`、`--version` 和参数错误除外。退出码 **0** 达到所选策略，**1** 结果不完整、阻止、失败或策略未通过，**2** 用法错误。遇到进程中断、超时或无 JSON 时按未通过处理。错误细节见报告中的 `stage` 和 `code` 或旧命令的分项状态。`--details` 可能披露私有路径。命令行重定向由 shell 负责，可能覆盖已有文件。

| 命令 | SDK 函数 | 退出 0 的条件 |
| --- | --- | --- |
| `verify BUNDLE` | `verify_bundle` | `integrity.status=passed` |
| `handoff BUNDLE SIDECAR` | `verify_handoff` | `binding` 与 `integrity` 都为 `passed` |
| `audit --repo DIR` | `audit_repository` | `audit.status=clear`，默认也接受 `attention`。`--fail-on warnings` 可收紧 |
| `inventory BUNDLE` 或 `inventory --repo DIR` | `inventory_bundle`、`inventory_repository` | `read` 或带 `--output` 的 `recorded` |
| `snapshot --repo DIR --output FILE` | `snapshot_repository` | `saved`，可带 `--expect` |
| `drill --repo DIR` | `drill_repository` | `passed`，含 `project_zip_readback=passed` |
| `contract --vite MANIFEST --prefix dist --output FILE` | `vite_contract` | `saved`，只读已有构建清单 |
| `triage INVENTORY SOURCES… --contract FILE` | `triage` | `ready` 或 `scope-saved`。单独检查 `project_status` |
| `rescue INVENTORY SOURCES…` | `rescue` | `ready` 或 `recovered` |
| `salvage INVENTORY SOURCES… --expect ID` | `salvage` | `ready` 或 `recovered`。来源包完整性始终未确认 |
| `reserve INVENTORY SOURCES… --expect ID` | `reserve` | `ready`、`saved` 或无需新增文件的 `already-covered` |
| `compact BUNDLE --expect ID` | `compact_bundle` | `ready`、已回读的 `saved` 或没有更小副本的 `unchanged`。仅 `saved` 会创建文件 |
| `replay INVENTORY SOURCES… --expect ID --receipt JSON --result FILE` | `replay_recovery` | `passed`，计划和恢复结果均 `matched` |
| `restore BUNDLE --expect ID --output FILE` | `restore_bundle` | `restored` |
| `schema NAME` | `protocol_schema` | 输出本地 Draft 2020-12 Schema |

`rescue`、`salvage`、`reserve`、[`compact`](docs/STORAGE.md) 不带 `--output` 时只预演。写入均要 `--expect`，目标必须为新文件，父目录须支持硬链接。`triage` 缩小范围后另有自己的编号，详见[组件案例](docs/CASES.md)。`schema` 支持 `inventory`、`contract`、`drill`、`recovery`、`reserve`、`compact` 和 `triage`。JSON Schema 只检查结构，字节、路径冲突及跨字段关系由实现复核。集成时识别 `schema` 再判断状态，拒绝未知成功声明。

## Python 示例

在上面的 `reading-list` 目录执行。SDK 返回可序列化的字典。路径可用字符串或 `Path`，可选参数用关键字传入。完整签名和默认值见[类型定义](tools/__init__.pyi)。

```python
from pathlib import Path
import lifeboat_recovery as lb

base = Path("inputs")
sources = [base / "recent.lifeboat", base / "older.lifeboat"]
reference = base / "inventory.json"
pin = "00cb12737f3a71376a6f19e45d7aa86aa1d57d93d934709040bb44a314fa3fb0"
plan = lb.rescue(reference, sources, expect=pin)
if plan["schema"] != "lifeboat.rescue.v1" or plan["status"] != "ready":
    raise SystemExit("Recovery blocked or incomplete")
print(plan["available_files"], plan["plan_id"])
assessment = lb.triage(reference, sources, contract=base / "contract.json", expect=pin)
print(assessment["status"], assessment["project_status"])
```

## 显式执行为独立步骤

只有 `lifeboat execute BUNDLE --profile PROFILE --image IMAGE --timeout 120` 或 `execute_bundle` 会运行项目。另有兼容脚本 `tools/verify.py --execute`。仅在授权、可丢弃的隔离 Linux 主机上使用已审查、预载的镜像 ID `sha256:…` 或 `仓库@sha256:…`。禁止自动拉取，超时范围 1–600 秒。Docker 共享宿主内核。不要向不可信代码提供凭据。详情见[安全说明](SECURITY.md)。

| 配置 | 检查范围 |
| --- | --- |
| `python-compile` | 至少存在一个 `.py` 文件且编译成功 |
| `python-test` | unittest 找到至少一项测试并通过 |
| `node-build`、`node-test` | npm 离线执行显式指定的 build 或 test，缺依赖可能失败 |

`execute` 要求完整性和执行都通过。没有运行的命令绝不代表测试通过。`[mcp]` 可选依赖只用于[本机只读适配器](MCP.md)。本开发版会固定 v1 结构和示例用于回归，在正式兼容承诺前请锁定提交或 wheel 摘要。
