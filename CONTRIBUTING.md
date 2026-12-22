# 参与 Lifeboat

最有帮助的贡献包括可复现的恢复失败、实际构建产物遗漏、可审查的纯数据适配器、不同环境的兼容性报告和无障碍反馈。请附最小的合成样本、预期与实际结果、版本和系统。删除真实项目、私有路径和凭据。安全问题请遵循[私下报告流程](SECURITY.md)。

## 准备开发环境

在可信源码根目录创建虚拟环境。示例使用 Python 3.12、Git、Node 24 和 npm。Windows 可以在 PowerShell 中激活 `.venv\Scripts\Activate.ps1`。开发依赖与安装浏览器可能需要网络。基础应用和 SDK 不依赖这些开发工具。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm ci --prefix tests/browser-tools --ignore-scripts --no-audit --no-fund
python -m playwright install chromium webkit
```

Linux 缺少浏览器系统依赖时可在可丢弃的开发机上按 Playwright 文档安装。命令行脚本需从仓库根目录运行。不要在不受信的项目中执行这些开发命令。

## 本地检查

```sh
python scripts/build_web.py --check
ruff check tools tests benchmarks drill scripts examples
ruff format --check tools tests benchmarks drill scripts examples
pyright
coverage run -m unittest discover -s tests
coverage report
for suite in tests/*.test.cjs; do node "$suite" || exit 1; done
python benchmarks/recovery.py --rounds 42
python benchmarks/privacy.py
```

UI 源文件在 [web](web)，公共筛查特征在 [tools/retention.json](tools/retention.json)。改动后运行 `python scripts/build_web.py`，把生成的 `index.html` 一起提交。检查离线页面不能依赖 CDN、额外脚本或外部字体。真实下载测试单独运行。

```sh
python tests/browser_e2e.py --engine chromium
python tests/browser_e2e.py --engine webkit
python tests/vite_e2e.py --vite "$PWD/tests/browser-tools/node_modules/.bin/vite"
python tests/accessibility.py --axe "$PWD/tests/browser-tools/node_modules/axe-core/axe.min.js"
python tests/contrast.py
```

## 构建和集成

使用干净检出。构建器只读取已定义的源码、许可证和元数据，创建两个不同的临时目录，验证两次产生的 wheel 内容和字节。使用已安装的构建依赖，不自动下载依赖。`SOURCE_DATE_EPOCH` 默认使用 ZIP 时间下限。同一工具链、模式和解释器条件下检查可复现性。

```sh
work="$(mktemp -d)"
python scripts/build_wheel.py --output "$work/dist"
python -m pip install --force-reinstall --no-deps --no-index "$work"/dist/*.whl
pyright --pythonpath "$(command -v python)" examples/first_recovery.py
python -I examples/first_recovery.py
node tests/handoff.test.cjs "$work/mcp"
python tests/mcp_smoke.py "$work/mcp"
lifeboat drill --repo . --contract examples/lifeboat.contract.json --fail-on-omissions
python -I tests/self_recovery.py --wheel "$work"/dist/*.whl
```

Docker 合成测试需要单独的、可丢弃的 Linux Docker 主机。使用[工作流](.github/workflows/ci.yml)里固定的 Python 镜像摘要，仅运行已审查的合成输入。基准测试、失效实验与真实案例见[评测](docs/EVALUATION.md)。

## 在别的项目中使用

1. 只需要演练时，按 [Actions 指南](AUDIT.md)接入只读 Action。需要本地集成时使用 `lifeboat_recovery` 的[类型签名](tools/__init__.pyi)。无需修改项目的业务代码。
2. 将构建元数据转换为 [contract v1](FORMAT.md)。先列出入口，再为每条已知关系输出一对精确的使用路径和依赖路径。在适配器自己的可信构建阶段运行，禁止从被检查目录动态加载插件。
3. 提交一个能在没有网络的情况下消费的 JSON 文件，以及一份缺失延迟资源的反例。测试有效版本、删除依赖、移位、循环、未声明路径和不可信文本。核对 `lifeboat schema contract` 与完整解析器。适配器应显式列出不覆盖的依赖种类。
4. 需要 Agent 读取结果时使用[只读 MCP](MCP.md)。不要把文件执行、目录枚举或原始内容导出塞进验证接口。

## 维护约定

- 保持 v1 归档的安全兼容性。扩展协议前先说明旧读者、旧报告、编号与升级路径。改变规范化或成功语义要用新版本号。新增字段不得改变旧字段的含义。旧的严格接收器拒绝未知字段时提供新模式或新模式版本。
- 改动 Python 公共 API 时同步 `tools/__init__.pyi`、CLI、对应的 Schemas、正负样本和跨端验证。添加工具模块或构建输入时，按依赖关系更新[自身恢复图](examples/lifeboat.contract.json)，独立检查变更，再更新[工作流固定编号](.github/workflows/recovery-audit.yml)。
- 新建或刷新基准数据时注明代码提交、运行环境、种子、分母和失败样本。保留不利结果，不以单次耗时设定跨机器承诺。上传前移除任何私有路径和源数据。
- PR 应说明用户问题、反例、改动边界、恢复或回退方法、执行过的验证与未验证范围。依赖和 Action 版本变更需核对发布来源。合并、部署、打标签和发布各自独立，见[发布清单](RELEASE.md)。
