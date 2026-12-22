# Lifeboat · 项目救生舱

**备份能打开，项目还原得回来吗？** Lifeboat 让你在文件完好时留下一张清单，定期演练恢复。真出问题时，可以从多份残缺备份中找回内容一致的文件，即使文件已经改名。

[快速上手](QUICKSTART.md) · [English guide](docs/ENGLISH.md) · [实验与数据](docs/EVALUATION.md) · [安全边界](SECURITY.md) · [发布验收](RELEASE.md)

**本分支是 1.1.0.dev0 开发版。** 以下多包恢复、备用包、组件评估和 CI 演练功能属于开发版。上一正式版 [v1.0.0](https://github.com/yind473-wq/Lifeboat/releases/tag/v1.0.0) 的界面和功能不同。

## 先试一次，不用自己的文件

下载本分支的 [index.html](index.html)，在支持 Web Crypto 的电脑浏览器打开。iPhone 上请使用可信的 HTTPS 页面。网页在本地处理文件，不上传项目，也不执行导入的代码。

1. 进入 **多包恢复**，点 **开始恢复练习**。第一份备份只匹配 4 个文件中的 2 个。
2. 点 **加入第二份示例备份**。核对结果应为 **4 / 4**，样式表从 `legacy.css` 找回。
3. 点 **复核并下载恢复包**。回到 **检查与备份**，打开 `recovered.lifeboat`，再点 **原样恢复为 ZIP**。

真实项目要保管三样东西。**救生包**含文件，**恢复清单**记录应有的路径和内容摘要，**清单编号**用来核对清单有没有变。编号应另存到可信位置。清单无法凭空还原丢失的字节。救生包和普通 ZIP 都没有加密。

## 给开发者

在可信源码目录用 Python 3.10 或更新版本运行。基础功能只依赖标准库，仓库检查需要本地 Git。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps .
python -I examples/first_recovery.py --keep reading-list
lifeboat drill --repo . --contract examples/lifeboat.contract.json --fail-on-omissions
```

Windows 可用 `.venv\Scripts\Activate.ps1` 激活环境。最后一条命令需要完整的 Git 检出目录，下载的源码 ZIP 可以运行前面的练习。已有 wheel 时可以[离线安装](SDK.md)。

| 你遇到的情况 | 入口 | 结果能说明什么 |
| --- | --- | --- |
| AI 工作区即将关闭 | `inventory`、`snapshot` 或网页备份 | 固定保留文件，记录排除项 |
| 有了备份，想确认能否恢复 | `drill` 与 [GitHub Action](AUDIT.md) | 用 Git 中的字节核对救生包和还原的 ZIP |
| 多份旧包各缺一部分 | `rescue` | 找出覆盖可用内容所需的最少来源，按原路径重建 |
| 只剩普通 ZIP 或局部损坏包 | `salvage` | 逐文件匹配可信清单，跳过读不出的条目 |
| 担心再丢一份备份 | `reserve` | 补存只有一个来源的内容，逐份模拟丢失 |
| 存储或传输空间有限 | [`compact` 和网页压缩副本](docs/STORAGE.md) | 逐项试压，复核原始清单和所有文件。另存更小的副本 |
| 同一仓库里仅一个组件能救 | `triage`、`contract --vite` | 沿依赖图显示影响链，显式生成范围更小的独立清单 |
| 要复核一次恢复记录 | `replay` | 用原输入重新计算计划，再核对实际输出 |
| 需要给另一个开发者或 AI 交接 | [迁移包](HANDOFF.md)、[只读 MCP](MCP.md) | 验证记录绑定，向客户端返回汇总结果 |

## 用真实项目检验

在 [QCILens 两个公开提交的只读实验](docs/CASES.md)中，另一版本仅匹配目标的 27/32 个文件。声明的 Android 范围仍能找回全部 9 个文件。备份齐全时另做一份 20,421 字节的备用包，轮流移去三个来源中的任一个，三次都还原了 32 个原始文件。详细条件、未覆盖部分和复现命令见[实验报告](docs/EVALUATION.md)。

[五种语言项目的 15 个公开提交](docs/STORAGE.md)还给出了一个限制。新旧版本差异很大时，备用包可能接近完整包的大小。30 次单份丢失演练都找回了保留的文件，但有 8 个提交存在排除项，未通过零排除检查。

**文件一致、来源可信、程序能运行是三件事。** 保存原件，单独保管编号，分享前复查文件和排除项。敏感信息筛查有误报和漏报。真机 Safari、外部用户和独立安全审查仍待验收。

## 深入了解

- [操作教程与常见错误](QUICKSTART.md) · [CLI 和 Python SDK](SDK.md) · [可复现实例](docs/CASES.md)
- [技术架构](docs/ARCHITECTURE.md) · [归档与恢复协议](FORMAT.md) · [JSON Schemas](tools/schemas)
- [设计取舍、同类工具与研究路线](docs/RESEARCH.md) · [接入与贡献](CONTRIBUTING.md) · [更新记录](CHANGELOG.md)

MIT license. See [LICENSE](LICENSE).
