function scan(files, name) {
  const paths = new Set(files.map((f) => f.path)),
    issues = [],
    external = new Map(),
    deps = [],
    limit = 500;
  let omitted = 0;
  const add = (severity, kind, file, detail) => {
    if (issues.length < limit) issues.push({ severity, kind, file, detail });
    else omitted++;
  };
  const unique = new Set();
  function once(sev, kind, file, detail) {
    let k = [kind, file, detail].join("|");
    if (!unique.has(k)) {
      unique.add(k);
      add(sev, kind, file, detail);
    }
  }
  const resolve = (file, ref) => {
    let clean = ref.split(/[?#]/)[0];
    try {
      clean = decodeURIComponent(clean);
    } catch {}
    if (!clean || clean.startsWith("/") || clean.includes("${")) return null;
    let dir = file.includes("/") ? file.slice(0, file.lastIndexOf("/") + 1) : "";
    return norm(dir + clean);
  };
  function checkRef(file, ref) {
    if (!ref || /^(#|data:|blob:|mailto:|tel:|javascript:|https?:|\/\/)/i.test(ref)) return;
    if (ref.startsWith("/")) {
      once("info", "根路径资源", file, "存在站点根路径引用，需要部署时验证");
      return;
    }
    let p = resolve(file, ref);
    if (!p) return;
    if (
      ![
        p,
        ...[
          ".js",
          ".jsx",
          ".ts",
          ".tsx",
          ".json",
          ".css",
          "/index.js",
          "/index.ts",
          "/index.tsx",
        ].map((x) => p + x),
      ].some((x) => paths.has(x))
    )
      once("warn", "疑似缺失资源", file, p);
  }
  for (let f of files) {
    if (excluded.test(f.path)) continue;
    if (/\.(zip|lifeboat)$/i.test(f.path))
      add(
        "warn",
        "未检查嵌套归档",
        f.path,
        "归档按原文件处理，内部的敏感文件不会自动排除。分享前请单独检查。",
      );
    if (f.note) add("warn", "未扫描", f.path, f.note);
    if (/(^|\/)\.env($|\.(?!example$|sample$|template$)[^/]+$)/i.test(f.path))
      add("high", "敏感配置文件", f.path, "不要直接公开；检查是否含凭据");
    if (f.text === null) continue;
    let t = f.text;
    if (secretPattern.test(t))
      once("high", "疑似凭据", f.path, "检测到可能的密钥或口令；内容未记录，请人工检查");
    if (/\.(html?|css|scss|[cm]?[jt]sx?|json|svg)$/i.test(f.path)) {
      let re = /https?:\/\/[^\s"'<>`\\)]+/gi;
      let m;
      while ((m = re.exec(t))) {
        try {
          let host = new URL(m[0]).hostname.toLowerCase();
          if (!external.has(host) && external.size >= 200) continue;
          if (!external.has(host)) external.set(host, new Set());
          external.get(host).add(f.path);
          if (
            /chatgpt\.site$|oaiusercontent\.com$|oaistatic\.com$|claude\.ai$|anthropic\.com$|blob\.core\.windows\.net$/.test(
              host,
            )
          )
            once("warn", "疑似平台依赖", f.path, host + "（需验证是否长期可用）");
        } catch {}
      }
    }
    if (/\.(html?|svg)$/i.test(f.path)) {
      let re = /\b(?:src|href|poster)\s*=\s*["']([^"']+)["']/gi,
        m;
      while ((m = re.exec(t))) checkRef(f.path, m[1]);
    }
    if (/\.(css|scss|html?)$/i.test(f.path)) {
      let re = /url\(\s*["']?([^"')\s]+)["']?\s*\)/gi,
        m;
      while ((m = re.exec(t))) checkRef(f.path, m[1]);
    }
    if (/\.[cm]?[jt]sx?$/i.test(f.path)) {
      let re = /(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)["'](\.{1,2}\/[^"']+)["']/g,
        m;
      while ((m = re.exec(t))) checkRef(f.path, m[1]);
    }
    if (/(^|\/)package\.json$/.test(f.path)) {
      try {
        let p = JSON.parse(t),
          dir = f.path.slice(0, -"package.json".length),
          locks = [
            "package-lock.json",
            "pnpm-lock.yaml",
            "yarn.lock",
            "bun.lock",
            "bun.lockb",
          ].filter((x) => paths.has(dir + x));
        deps.push({
          file: f.path,
          packages: Object.keys({ ...p.dependencies, ...p.devDependencies }),
          scripts: Object.keys(p.scripts || {}),
          lockfiles: locks,
        });
        if (!locks.length) add("warn", "缺少依赖锁文件", f.path, "重新安装时版本可能变化");
        if (!p.scripts?.build) add("info", "未声明 build 脚本", f.path, "可能需要人工确定构建入口");
      } catch {
        add("warn", "清单解析失败", f.path, "package.json 不是有效 JSON");
      }
    }
  }
  let scanned = files.filter((f) => f.text !== null && !excluded.test(f.path)).length,
    ignored = files.filter((f) => excluded.test(f.path)).length;
  if (!scanned) add("warn", "缺少可读源码", "项目", "无法进行有意义的静态检查");
  if (!files.some((f) => /(^|\/)README(?:\.[^/]+)?$/i.test(f.path)))
    add("info", "缺少 README", "项目", "建议记录运行环境和启动步骤");
  if (omitted)
    issues.push({
      severity: "warn",
      kind: "输出已截断",
      file: "项目",
      detail: `另有 ${omitted} 项未列出`,
    });
  issues.sort(
    (a, b) =>
      ["high", "warn", "info"].indexOf(a.severity) - ["high", "warn", "info"].indexOf(b.severity),
  );
  return {
    schema: "lifeboat.manifest.v1",
    name,
    createdAt: new Date().toISOString(),
    counts: { files: files.length, scanned, ignored, bytes: files.reduce((n, f) => n + f.size, 0) },
    issues,
    external: [...external].map(([host, refs]) => ({ host, files: [...refs] })),
    dependencies: deps,
    files: files
      .filter((f) => !excluded.test(f.path))
      .map((f) => ({ path: f.path, bytes: f.size })),
    verification: "static-only; no build, network probing or project execution",
  };
}
function recoveryPlan(files, report) {
  const kept = planPack(files, report, false),
    map = new Map(kept.keep.map((f) => [f.path, f])),
    targets = [],
    rootOf = (p) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : ""),
    at = (root, name) => (root ? root + "/" + name : name),
    exists = (root, name) => map.has(at(root, name)),
    read = (root, name) => map.get(at(root, name))?.text,
    roots = new Set();
  for (const p of map.keys())
    if (
      /(^|\/)(package\.json|pyproject\.toml|requirements\.txt|Package\.swift|project\.yml|settings\.gradle(?:\.kts)?|index\.html)$/.test(
        p,
      )
    )
      roots.add(rootOf(p));
  const add = (root, kind, evidence, environment, commands, warnings) =>
    targets.push({
      root: root || ".",
      kind,
      evidence,
      environment,
      commands,
      warnings,
      status: "not-executed",
    });
  for (const root of [...roots].sort()) {
    if (exists(root, "package.json")) {
      let p;
      try {
        p = JSON.parse(read(root, "package.json"));
        if (!p || typeof p !== "object" || Array.isArray(p)) throw Error();
      } catch {
        add(
          root,
          "Node.js（清单无效）",
          ["package.json"],
          "人工检查",
          [],
          ["package.json 无法解析；不生成命令。"],
        );
        p = null;
      }
      if (p) {
        let deps = { ...p.dependencies, ...p.devDependencies },
          kind =
            deps.remotion || deps["@remotion/cli"]
              ? "Remotion"
              : deps.next
                ? "Next.js"
                : deps.react
                  ? "React"
                  : deps.vue
                    ? "Vue"
                    : deps.svelte
                      ? "Svelte"
                      : "Node.js";
        let locks = [
            ["npm", "package-lock.json"],
            ["pnpm", "pnpm-lock.yaml"],
            ["yarn", "yarn.lock"],
            ["bun", "bun.lock"],
            ["bun", "bun.lockb"],
          ].filter(([, n]) => exists(root, n)),
          managers = [...new Set(locks.map(([m]) => m))],
          declared = typeof p.packageManager === "string" ? p.packageManager.split("@")[0] : "",
          warnings = [],
          commands = [],
          manager = managers.length === 1 ? managers[0] : null;
        if (!manager || (declared && declared !== manager)) {
          warnings.push("缺少唯一、匹配的锁文件；先人工确认包管理器，不自动安装。");
          manager = null;
        }
        if (p.workspaces)
          warnings.push("检测到 monorepo/workspaces；需要保留工作区根目录并核对内部包。");
        if (manager) {
          let install = {
            npm: "npm ci --ignore-scripts",
            pnpm: "pnpm install --frozen-lockfile --ignore-scripts",
            bun: "bun install --frozen-lockfile --ignore-scripts",
          }[manager];
          if (manager === "yarn") {
            let modern = /^yarn@(?:[2-9]|\d{2,})\./.test(p.packageManager || "");
            if (modern)
              warnings.push("Yarn 现代版本请审查配置和插件后执行 yarn install --immutable。");
            else if (/^yarn@1\./.test(p.packageManager || ""))
              install = "yarn install --frozen-lockfile --ignore-scripts";
            else warnings.push("Yarn 主版本未知，不猜测安装命令。");
          }
          if (install) commands.push(install);
          for (const script of ["build", "test"])
            if (typeof p.scripts?.[script] === "string") commands.push(manager + " run " + script);
        }
        if (kind === "Remotion")
          warnings.push(
            "渲染需要浏览器、字体、视频素材及实际 composition 验证；build 不等于视频渲染成功。",
          );
        warnings.push(
          "安装和脚本可能执行第三方代码或联网；先审查，在一次性隔离环境运行，不传入密钥。",
        );
        add(
          root,
          kind,
          [
            "package.json",
            ...locks.map((x) => x[1]),
            ...[".nvmrc", ".node-version"].filter((n) => exists(root, n)),
          ],
          "Node.js；依据 engines、.nvmrc、.node-version 和 packageManager 锁定版本（若缺失则人工确认）",
          commands,
          warnings,
        );
      }
    }
    if (exists(root, "pyproject.toml") || exists(root, "requirements.txt")) {
      let uv = exists(root, "uv.lock"),
        req = exists(root, "requirements.txt"),
        poetry = exists(root, "poetry.lock"),
        commands = [],
        warnings = [
          "检查 Python 版本、项目入口和原生系统库；requirements.txt 不一定锁定全部传递依赖。Windows 使用 .venv\\Scripts\\python.exe 替代 .venv/bin/python。",
          "依赖安装可执行代码；仅在隔离环境、审查后运行。",
        ];
      if ([uv, poetry].filter(Boolean).length > 1)
        warnings.push("发现多个锁文件，先确认使用哪个工具。");
      else if (uv) commands.push("uv sync --locked");
      else if (poetry) commands.push("poetry install");
      else if (req)
        commands.push(
          "python -m venv .venv",
          " .venv/bin/python -m pip install -r requirements.txt".trim(),
        );
      else warnings.push("缺少明确的依赖锁定方式。");
      add(
        root,
        "Python",
        ["pyproject.toml", "requirements.txt", "uv.lock", "poetry.lock", ".python-version"].filter(
          (n) => exists(root, n),
        ),
        "Python；使用 requires-python 或 .python-version（如存在）",
        commands,
        warnings,
      );
    }
    let swift = exists(root, "Package.swift"),
      xcode =
        exists(root, "project.yml") && /\bplatform:\s*iOS\b/i.test(read(root, "project.yml") || "");
    if (swift)
      add(
        root,
        "Swift Package",
        ["Package.swift", ...(exists(root, "Package.resolved") ? ["Package.resolved"] : [])],
        "Swift toolchain；依据 Package.swift 的 tools-version",
        ["swift test"],
        ["如果包含 Apple SDK 专属 API，需 macOS；外部依赖需要审查。"],
      );
    if (xcode)
      add(
        root,
        "iOS / XcodeGen",
        ["project.yml"],
        "macOS + Xcode + XcodeGen",
        ["xcodegen generate", "xcodebuild -list"],
        ["先查看 scheme 再选择真机或模拟器构建目标；IPA 签名与设备授权需独立完成。"],
      );
    if (exists(root, "settings.gradle") || exists(root, "settings.gradle.kts")) {
      let wrap =
        exists(root, "gradlew") &&
        exists(root, "gradle/wrapper/gradle-wrapper.jar") &&
        exists(root, "gradle/wrapper/gradle-wrapper.properties");
      add(
        root,
        "Gradle / Android 候选",
        [
          "settings.gradle",
          "settings.gradle.kts",
          "gradlew",
          "gradle/wrapper/gradle-wrapper.properties",
        ].filter((n) => exists(root, n)),
        "JDK + Gradle；Android 项目另需匹配 SDK",
        wrap ? ["bash gradlew tasks"] : [],
        [
          wrap
            ? "核对 wrapper 来源及校验和，再选择实际构建任务。"
            : "Gradle wrapper 不完整；需人工恢复。",
        ],
      );
    }
    if (exists(root, "index.html") && !exists(root, "package.json"))
      add(
        root,
        "静态网页",
        ["index.html"],
        "现代浏览器；本地 HTTP 服务",
        ["python -m http.server 8000 --bind 127.0.0.1"],
        ["仅在审查源码后访问本地网页；可能仍需要外部资源。"],
      );
  }
  return {
    schema: "lifeboat.recovery-plan.v1",
    project: report.name,
    status: "plan-only",
    targets,
    omitted: kept.omit.map((x) => ({ path: x.path, reason: x.reason })),
    warnings: [
      "根据默认归档保留文件生成；命令仅供人工审查，不自动执行。",
      "不注入凭据；隔离环境中验证网络、依赖与运行结果。",
      "未识别的项目需人工检查。",
    ],
  };
}
function recoveryMarkdown(p) {
  return [
    "# Lifeboat 项目恢复计划",
    "",
    "项目：" + p.project,
    "状态：仅生成计划，未执行构建。",
    "",
    ...p.warnings.map((w) => "- " + w),
    ...p.targets.flatMap((t) => [
      "",
      "## " + t.kind + " · " + t.root,
      "依据：" + t.evidence.join(", "),
      "环境：" + t.environment,
      ...t.warnings.map((w) => "- " + w),
      ...t.commands.map((c) => "    " + c),
    ]),
    ...(p.targets.length ? [] : ["", "未识别框架；请查看 README 与项目结构。"]),
    "",
    "默认排除文件数：" + p.omitted.length,
  ].join("\n");
}

function handoff(r) {
  return [
    "请继续开发我提供的原始项目。先核对文件与运行环境，不执行不可信脚本，不要求或输出密钥。以下为 Lifeboat 静态检查结果，不代表真实构建验证。",
    "项目：" + r.name,
    "文件数：" + r.counts.files + "；已扫描文本：" + r.counts.scanned,
    "优先处理：",
    ...r.issues.slice(0, 30).map((i) => `- [${i.severity}] ${i.kind} — ${i.file}: ${i.detail}`),
    "外部依赖域名：" + (r.external.map((e) => e.host).join(", ") || "未发现"),
    "请先修复缺失资源及依赖锁定问题，再在隔离环境中构建、测试，提供可重复执行的步骤。",
  ].join("\n");
}
