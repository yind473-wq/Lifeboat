# 持续检查恢复能力

`audit` 读取 Git 提交的元数据，给出风险提示。`drill` 真正生成临时救生包、还原普通 ZIP，再按 Git 的原始字节逐一核对。二者都需要可信的 Git、仓库配置和 Python ≥ 3.10。不会检出子模块、执行项目脚本、安装项目依赖或主动下载 LFS 内容。

## 先在本机演练

```sh
lifeboat audit --repo .
lifeboat audit --repo . --fail-on warnings
lifeboat drill --repo . --fail-on-omissions
lifeboat drill --repo . --against ../project.lifeboat --contract recovery.json --details
```

指向 Git 根目录。第一条默认只在无法审计时失败。第二条对警告也返回非零。审计检查最近祖先目录的 Node 锁文件、管理器声明、可能敏感的文件名、符号链接、Gitlink、大文件、根目录 LFS 配置。锁文件内容、工作区成员、泄漏和外部依赖没有经过验证。上限 50,000 条跟踪记录、500 份 `package.json`，单份超过 512 KiB 标记不可读。

**先确定恢复目标**。给 CI 一个极小的 `recovery.json`，按你的项目修改下面的路径。箭头从使用方指向它需要的文件。只接受数据，不接受命令。也可由 [Vite 清单](docs/CASES.md)生成。

```json
{
  "schema": "lifeboat.contract.v1",
  "entrypoints": ["index.html"],
  "edges": [["index.html", "src/main.js"], ["src/main.js", "src/catalog.js"]]
}
```

先在可信版本运行 `lifeboat drill --repo . --contract recovery.json --details`。核对依赖和 `contract.contract_id`，在受保护的工作流中指定 `--expect-contract` 或下面的 `expect-contract`。文件内容更新不改变图编号。若有人从图中删除依赖，旧编号将拒绝新的要求。只有在独立评审后才能更新该编号。未绑定时，报告只评估当次提供的图。

## 接入另一个仓库

下面的完整示例只依赖一份 Git 检出，首次接入无需编写恢复图。选用包含演练功能的固定开发提交。采用前审查代码和固定的 Actions 版本，在目标仓库保留只读权限。

```yaml
name: Restore rehearsal
on: [push, pull_request]
permissions:
  contents: read
jobs:
  restore:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - uses: yind473-wq/Lifeboat/drill@a49e7fbd1d6c3bb9274dcc743676fb42ac228c89
        id: restore
        with:
          fail-on-omissions: 'true'
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        if: always()
        with:
          name: lifeboat-restore-evidence
          path: ${{ steps.restore.outputs.report }}
          if-no-files-found: error
```

需要恢复图时，在 `fail-on-omissions` 同级添加 `contract: recovery.json` 和 `expect-contract: '已审核的64位十六进制编号'`。省略编号表示仅按当前图演练，显式空值会阻止检查。路径相对于检出根目录。实际部署时把编号和门禁工作流放在受保护的配置中，避免同一变更同时改动检查和被检查的内容。不要在不可信的 PR 上运行带写权限的 `pull_request_target`。本仓库的[自身回归工作流](.github/workflows/recovery-audit.yml)使用本地 Action 测试开发中的实现。

另一个可选步骤是 `uses: yind473-wq/Lifeboat@a49e7fbd1d6c3bb9274dcc743676fb42ac228c89`，输入 `fail-on: warnings` 可把元数据提示作为门禁。两个 Action 的 `report` 输出均为临时 JSON 路径，默认不列出源码、路径和包名。报告仍有提交号、摘要和统计。核对保留时长和访问权限。

## 判断结果

- `passed` 要求目标完整，普通 ZIP 回读成功，所选策略通过。未要求零排除时务必检查 `omitted` 和 `exclusions`。`execution` 始终为 `not-run`。
- `incomplete` 表示有效输入与期望有差异，或未满足声明的策略。检查 `comparison`、`contract` 和本机的 `--details`。先保留原件。
- `blocked` 表示输入或环境不允许完成检查。例如读取失败、编号改变或路径不安全。不可将此状态当作空项目放行。
- 升级审计规则可能改变排除项。跨版本恢复请保留原来的清单和工具版本。CI 上的临时往返无法代替对**实际保管的备份**定期运行 `--against`。

详细接口见 [SDK.md](SDK.md)、[协议](FORMAT.md)和[安全边界](SECURITY.md)。
