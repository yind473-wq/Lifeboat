# 三个可复现实验

以下命令从本分支源码根目录运行，使用 POSIX shell 和[开发版 CLI](../SDK.md)。使用新的临时目录，保留原件。案例中的故障由测试脚本在副本中控制。没有实际生产数据丢失的叙述，也没有将这些实验当作外部用户验收。

## 1 · 同一代码库里，哪个组件先能恢复

[QCILens](https://github.com/yind473-wq/QCILens) 同时包含 Android、iOS 和 Swift 包。选择两个固定的公共提交，目标为 [6dd8593](https://github.com/yind473-wq/QCILens/commit/6dd8593d3cc5f2c0aa1a02ed2acab1148eb17b98)，可用的另一份版本为 [a30290f](https://github.com/yind473-wq/QCILens/commit/a30290fd0da89910794a0de0b873df2f38e426de)。它们不需要在同一条发布线上。

只在下方两个新建的临时 Git 目录中设置 HEAD。获取对象需要网络，不检出项目文件，不写入远程，不执行项目代码。之后可离线完成验证。

```sh
work="$(mktemp -d)"
orig=6dd8593d3cc5f2c0aa1a02ed2acab1148eb17b98
peer=a30290fd0da89910794a0de0b873df2f38e426de
for sha in "$orig" "$peer"; do
  git init -q "$work/$sha"
  git -C "$work/$sha" fetch -q --no-tags --depth=1 https://github.com/yind473-wq/QCILens.git "$sha"
  git -C "$work/$sha" update-ref --no-deref HEAD "$sha"
done
python benchmarks/recovery.py --repo "$work/$orig" --peer "$work/$peer" \
  --contract examples/qcilens.contract.json --entry android/app/build.gradle
```

[复现实测](../benchmarks/results/recovery.json)包含三组真实文件实验。

| 条件 | 验证结果 |
| --- | --- |
| 目标提交有 32 个文件，87,837 字节。制作只保留其中 31 个的合法包 | 单包验证通过。`drill --against` 找到缺失路径。从另一份改名副本补回后，全部字节与独立的 Git 导出一致 |
| 给原始文件构造两份分别有一个受损条目的 ZIP | 两份合计 62 个条目匹配，2 个不可读。按内容合并后逐文件相等 |
| 目标包与另一提交的完整包同时可用 | 有 5 种内容只存在于一个逻辑来源。写出 20,421 字节备用包，随后轮流移走三个输入中的一个，三次真实重建均逐字节相等 |

最后模拟只剩另一个版本。先在可信阶段保存目标清单、图和各自的编号。以下编号是公开测试向量，不能套用到其他项目。

```sh
pin=f868f5c53f370e6dc31955b90e9aaa2c9eb01dca943fa550455570c6f0b96286
graph=b48e7e2928fa28979927c016f8e3a3454d0d59bf6ca1de51c9173ce55e6aec78
lifeboat inventory --repo "$work/$orig" --output "$work/inventory.json"
lifeboat snapshot --repo "$work/$peer" --output "$work/peer.lifeboat"
lifeboat triage "$work/inventory.json" "$work/peer.lifeboat" \
  --contract examples/qcilens.contract.json --expect "$pin" --expect-contract "$graph" --details
```

最后一条预期退出 1。仅能匹配 27/32 个目标文件。[手工声明的图](../examples/qcilens.contract.json)有 3 个入口、17 个必需路径，4 个无匹配，2 个入口受影响。例如 `Package.swift → Sources/QCICore/QoSParser.swift`。`android/app/build.gradle` 及该图中可达的路径全部可用。

只在明确接受缩小范围后运行以下步骤。工具确认原清单、完整图和选择的入口，生成新清单，并把范围外的路径保留为排除项。检查 `scope_inventory_id` 后使用新编号。

```sh
lifeboat triage "$work/inventory.json" "$work/peer.lifeboat" \
  --contract examples/qcilens.contract.json --expect "$pin" --expect-contract "$graph" \
  --entry android/app/build.gradle --save-scope "$work/android.json"
child=a41f415de3e8c91ec3655e0f137d3693c991b6cf61a1beb37e2dfee8e81b5334
lifeboat rescue "$work/android.json" "$work/peer.lifeboat" --expect "$child" \
  --output "$work/android.lifeboat"
lifeboat restore "$work/android.lifeboat" --expect "$child" --output "$work/android.zip"
```

实际结果为 9 个文件、51,926 字节、23 个范围外文件。测试另行遍历图求出文件集，逐文件对照目标提交。父项目仍然 `incomplete`。图来自人工声明，不能据此认定 Android SDK、签名、Gradle 缓存和所有编译依赖齐备。未构建 APK 或 IPA。

## 2 · 主页正常，点击后才出现的故障

[阅读清单示例](../examples/vite-site)把目录数据放在按需加载的模块里。[端到端测试](../tests/vite_e2e.py)调用锁定的 Vite 8.4.5 真实构建，将构建产物提交到一个临时 Git 仓库，用 `--manifest` 的结果生成依赖图，再通过回环 HTTP 服务让 Chromium 点击恢复后的页面。第二轮只在临时副本里去掉动态模块。

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
npm ci --prefix tests/browser-tools --ignore-scripts --no-audit --no-fund
python tests/vite_e2e.py --vite "$PWD/tests/browser-tools/node_modules/.bin/vite"
```

| 情况 | 普通往返 | 依赖图检查 | 打开首页 | 点击后 |
| --- | --- | --- | --- | --- |
| 完整产物 | 通过 | 通过 | 标题出现 | 3 项 |
| 已缺动态文件的提交 | 通过 | 缺少文件 | 标题出现 | 0 项，模块请求 HTTP 404 |

[实测报告](../benchmarks/results/vite.json)保存了从 HTML 入口经过主脚本到缺失模块的三段路径。入口文件和源码齐全，不能保证发布产物齐全。对已有 Vite 项目，在**可信构建阶段**生成清单后执行下面的转换。转换本身不运行构建器。

```sh
lifeboat contract --vite dist/.vite/manifest.json --prefix dist --output site.contract.json
```

`--prefix` 必须与归档中的相对路径一致。依赖图仅包含从入口可达的 `imports`、`dynamicImports`、`css` 和 `assets` 及识别出的 HTML 入口。未列入清单的公共资源、运行时 URL 和第三方 API 需另行声明或实测。对 Git 演练，只会检查已提交的产物。常见的 `dist` 可能被 Git 忽略，也会被网页默认重新打包规则排除。请在专用的产物检出目录或已归档的部署文件上验证，保留可信构建时记录的图，避免根据损坏现场重新生成。

## 3 · Lifeboat 恢复并重新构建自身

[回归测试](../tests/self_recovery.py)只针对可信的 Lifeboat 自身检出。完成[贡献指南](../CONTRIBUTING.md)的依赖安装后，在干净的 Git 根目录执行以下命令。

```sh
trial="$(mktemp -d)"
python scripts/build_wheel.py --output "$trial/dist"
python -m pip install --no-index --no-deps --force-reinstall "$trial"/dist/*.whl
python -I tests/self_recovery.py --wheel "$trial"/dist/*.whl
```

测试用已安装的工具从 HEAD 取清单，再由 Git 独立导出两份互补的普通 ZIP，所有文件都改变了路径。单份均不足，不能写出恢复包。当前测试合并恢复后另存压缩副本，用它颠倒来源顺序重放，再还原为 ZIP，并与 Git 独立导出的路径和字节逐项比对。只有完全一致才运行 Lifeboat 自身的构建器，比较网页和 wheel，最后在新虚拟环境安装重建后的 wheel，运行四文件练习。

[本地报告](../benchmarks/results/self.json)和 [GitHub Actions 报告](../benchmarks/results/self-ci.json)对应同一测试提交。文件数会随仓库发展变化。外部项目的构建和执行没有被加入常规恢复流程。
