let openedManifest = null;
function previewCounts(include, sharing = false) {
  // Keep only preview metadata in the change handler, never a previous project's bytes.
  const { keep, omit } = planPack(sourceFiles, current, include, { sharing });
  return { count: keep.length, omit };
}
function showPlan(prefix, { count, omit }) {
  const status = $(prefix + "Preview"),
    details = $(prefix + "Omissions");
  status.classList.toggle("warn", !count);
  status.textContent =
    "保留 " +
    count +
    " 个文件，排除 " +
    omit.length +
    " 个文件。" +
    (count ? "" : "没有可导出的文件，请检查原始项目。");
  details.hidden = !omit.length;
  if (!omit.length) details.open = false;
  const generated = [],
    nested = [],
    sensitive = [];
  for (const item of omit) {
    const group =
      item.reason === "nested-archive"
        ? nested
        : item.reason === "generated-or-dependency"
          ? generated
          : sensitive;
    group.push(item.path);
  }
  // Render filenames as text, never as markup. Do not copy file contents.
  const groups = [];
  if (sensitive.length)
    groups.push("疑似敏感文件或未扫描的文本（" + sensitive.length + "）\n" + sensitive.join("\n"));
  if (nested.length) groups.push("嵌套归档（" + nested.length + "）\n" + nested.join("\n"));
  if (generated.length)
    groups.push("生成目录或依赖目录（" + generated.length + "）\n" + generated.join("\n"));
  details.querySelector("pre").textContent = groups.join("\n\n");
}
function previewPack() {
  const defaults = previewCounts(false);
  $("transferOmissions").open = $("packOmissions").open = false;
  const shared = previewCounts(false, true);
  showPlan("transfer", shared);
  $("transfer").disabled = !shared.count;
  function updateLocalPreview() {
    const plan = $("includeSecrets").checked ? previewCounts(true) : defaults;
    showPlan("pack", plan);
    $("bundle").disabled = !plan.count;
    $("restore").disabled = openedManifest ? !sourceFiles.length : !plan.count;
  }
  $("includeSecrets").onchange = updateLocalPreview;
  updateLocalPreview();
}
function render(r, manifest = null) {
  resetSharing();
  openedManifest = manifest;
  $("exactRestore").hidden = !manifest;
  $("saveStatus").textContent = "";
  $("saveTitle").textContent = manifest ? "按当前筛选重新打包" : "保存备份";
  $("exactInfo").textContent = manifest
    ? "包含救生包中的全部 " + sourceFiles.length + " 个文件。原清单的排除项无法找回。"
    : "";
  if (manifest?.omitted.some((f) => f?.reason === "outside-selected-scope")) {
    $("exactInfo").textContent =
      "此包仅含选定组件。原项目中有其他文件未纳入，完整性校验仅覆盖所选范围。";
  }
  if (manifest && sourceFiles.some((f) => reservePath.test(f.path))) {
    $("exactInfo").textContent =
      "这是备用包，可能只含部分文件。请在“多包恢复”中配合原始项目清单和其他备份使用。";
  }
  $("restore").textContent = manifest ? "原样恢复为 ZIP" : "恢复为普通 ZIP";
  $("restore").classList.toggle("primary", Boolean(manifest));
  $(manifest ? "exactActions" : "packActions").append($("restore"));
  setRecord(null);

  for (let k of CONTEXT_FIELDS) $("ctx-" + k).value = "";
  $("transferStatus").textContent = "";
  current = r;
  $("result").classList.remove("hidden");
  $("backup").classList.add("active-work");
  $("project").textContent = r.name + " · " + (r.counts.bytes / 1024).toFixed(1) + " KB";
  $("stats").replaceChildren();
  for (let [label, value] of [
    ["导入文件", r.counts.files],
    ["已扫描文本", r.counts.scanned],
    ["高风险线索", r.issues.filter((x) => x.severity === "high").length],
    ["疑似缺失", r.issues.filter((x) => x.kind === "疑似缺失资源").length],
    ["外部域名", r.external.length],
    ["排除目录文件", r.counts.ignored],
  ]) {
    let d = document.createElement("div");
    d.className = "stat";
    let b = document.createElement("b");
    b.textContent = value;
    let s = document.createElement("small");
    s.textContent = label;
    d.append(b, s);
    $("stats").append(d);
  }
  $("summary").textContent =
    "检测覆盖：静态源码与常见资源引用。未执行构建；没有发现问题不代表项目可独立运行。";
  $("issues").replaceChildren();
  for (let i of r.issues) {
    let d = document.createElement("div");
    d.className = "issue";
    let s = document.createElement("strong");
    s.className = i.severity;
    s.textContent = i.kind;
    let p = document.createElement("div");
    p.textContent = i.file + " — " + i.detail;
    d.append(s, p);
    $("issues").append(d);
  }
  if (!r.issues.length) $("issues").textContent = "未发现当前规则覆盖的问题。";
  if (r.external.length) {
    let d = document.createElement("details"),
      s = document.createElement("summary");
    s.textContent = "外部域名清单（未联网验证）";
    let pre = document.createElement("pre");
    pre.textContent = r.external.map((e) => e.host + " · " + e.files.length + " 个文件").join("\n");
    d.append(s, pre);
    $("issues").append(d);
  }
  let plan = recoveryPlan(sourceFiles, r);
  $("recoveryTargets").replaceChildren();
  for (const t of plan.targets) {
    let d = document.createElement("div");
    d.className = "issue";
    let title = document.createElement("strong");
    title.textContent = t.kind + " · " + t.root;
    let details = document.createElement("pre");
    details.textContent = [t.environment, ...t.warnings, ...t.commands.map((c) => "$ " + c)].join(
      "\n",
    );
    d.append(title, details);
    $("recoveryTargets").append(d);
  }
  if (!plan.targets.length) $("recoveryTargets").textContent = "未识别框架；请人工检查。";
  $("handoff").textContent = handoff(r) + "\n\n" + recoveryMarkdown(plan);
  $("includeSecrets").checked = false;
  previewPack();
}
async function load(list) {
  if (!list.length) return;
  if (busy) {
    $("status").textContent = "当前操作尚未完成，请完成后重新选择文件。";
    return;
  }
  busy = true;
  current = null;
  sourceFiles = [];
  $("result").classList.add("hidden");
  $("backup").classList.remove("active-work");
  openedManifest = null;
  resetSharing();
  setRecord(null);
  $("verifyResult").textContent = "";
  $("status").textContent = "正在本地检查…";
  try {
    const { files, name, manifest, transfer, original } = await readProject(list);
    sourceFiles = files;
    render(scan(files, name), manifest);
    if (manifest) {
      const verification = $("verifyResult");
      verification.className = files.length ? "positive" : "warn";
      if (!files.length) {
        $("status").textContent =
          (transfer ? "迁移包" : "救生包") + "校验完成，但没有可恢复的项目文件。";
        verification.textContent =
          `清单列出 0 个项目文件，记录了 ${manifest.omitted.length} 个排除项。排除项无法从此包找回。`;
        $("exactInfo").textContent = "请保留原件，尝试其他备份，或从原平台重新导出项目。";
        $("issues").textContent = "救生包仅包含清单，无法检查项目内容。";
        return;
      }
      try {
        setRecord(await referenceFromBundle(manifest), true, original);
      } catch {
        $("exactInfo").textContent += " 此旧版清单无法用于多包恢复。";
      }
      verification.textContent =
        `救生包完整性验证通过：${files.length} 个归档文件 SHA-256 一致；原清单记录 ${manifest.omitted.length} 个排除项。未验证来源或可运行性。`;
    }
    $("status").textContent = transfer
      ? "迁移包校验完成。已核对内层救生包和项目文件，可在下方恢复为普通 ZIP。交接说明未经认证，未自动导入。"
      : manifest
        ? "救生包验证与静态检查完成。"
        : "静态检查完成；未上传任何文件。";
  } catch (e) {
    $("status").textContent = "导入失败：" + e.message;
  } finally {
    busy = false;
  }
}
for (let id of ["zip", "folder"])
  $(id).addEventListener("change", (e) => {
    load([...e.target.files]);
    e.target.value = "";
  });
for (let label of document.querySelectorAll("label.btn[for]"))
  label.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      $(label.htmlFor).click();
    }
  });
$("drop").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
});
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => {
  e.preventDefault();
  $("drop").classList.remove("over");
  load([...e.dataTransfer.files]);
});
$("demo").onclick = () => {
  if (busy) return;
  let samples = {
    "index.html":
      '<img src="assets/missing.png"><video src="https://demo.preview.chatgpt.site/video.mp4"></video>',
    "package.json": '{"dependencies":{"react":"^19.0.0"},"scripts":{"dev":"vite"}}',
    "README.md": "# Demo",
    "src/main.ts": 'import x from "./missing";',
  };
  sourceFiles = Object.entries(samples).map(([path, text]) => entry(path, enc.encode(text)));
  $("verifyResult").textContent = "";
  render(scan(sourceFiles, "示例项目（模拟）"));
  $("status").textContent = "示例项目检查完成。";
};
function download(data, type, name) {
  let u = URL.createObjectURL(data instanceof Blob ? data : new Blob([data], { type })),
    a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.hidden = true;
  document.body.append(a);
  try {
    a.click();
  } finally {
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 60000);
  }
}
$("restore").onclick = () => {
  if (!current || busy || !sourceFiles.length) return;
  const status = $(openedManifest ? "exactInfo" : "saveStatus");
  try {
    const files = openedManifest
      ? sourceFiles
      : exportPlan(sourceFiles, current, $("includeSecrets").checked).keep;
    const privateData = openedManifest
      ? openedManifest.sensitiveFilesIncluded !== false ||
        planPack(files, current, false).omit.some((o) => o.reason !== "generated-or-dependency")
      : $("includeSecrets").checked;
    if (privateData && !confirm("普通 ZIP 未加密，可能包含密钥。确定继续？")) return;
    download(writeZip(files), "application/zip", "restored-project.zip");
    status.textContent = "恢复 ZIP 已生成，共 " + files.length + " 个文件。未执行项目。";
  } catch (e) {
    status.textContent = "恢复失败。" + e.message;
  }
};
$("bundle").onclick = async () => {
  if (!current || busy) return;
  busy = true;
  $("includeSecrets").disabled = $("bundle").disabled = true;
  $("saveStatus").textContent = "正在计算 SHA-256 并归档…";
  try {
    let include = $("includeSecrets").checked;
    if (include && !confirm("救生包未加密，可能包含真实密钥。确定仅用于私人备份？")) {
      $("saveStatus").textContent = "已取消导出。";
      return;
    }
    let p = await pack(sourceFiles, current, include);
    const verified = await inspectDonor(p.zip, MAXTOTAL);
    setRecord(verified);
    download(p.zip, "application/zip", "project.lifeboat");
    $("saveStatus").textContent =
      `救生包已生成：${p.manifest.files.length} 个文件，排除 ${p.manifest.omitted.length} 个。请保存到文件。`;
  } catch (e) {
    $("saveStatus").textContent = "生成失败：" + e.message;
  } finally {
    busy = false;
    $("includeSecrets").disabled = $("bundle").disabled = false;
  }
};
$("planMd").onclick = () => {
  if (current)
    download(
      recoveryMarkdown(recoveryPlan(sourceFiles, current)),
      "text/markdown;charset=utf-8",
      "lifeboat-recovery.md",
    );
};
$("planJson").onclick = () => {
  if (current)
    download(
      JSON.stringify(recoveryPlan(sourceFiles, current), null, 2),
      "application/json",
      "lifeboat-recovery.json",
    );
};
$("md").onclick = () => {
  if (current)
    download(
      "# Lifeboat 恢复报告\n\n" + handoff(current) + "\n",
      "text/markdown;charset=utf-8",
      "lifeboat-report.md",
    );
};
$("json").onclick = () => {
  if (current)
    download(JSON.stringify(current, null, 2), "application/json", "lifeboat-manifest.json");
};
$("copy").onclick = async () => {
  if (!current) return;
  try {
    await navigator.clipboard.writeText(
      handoff(current) + "\n\n" + recoveryMarkdown(recoveryPlan(sourceFiles, current)),
    );
    $("status").textContent = "接续说明已复制。";
  } catch {
    $("handoff").parentElement.open = true;
    let range = document.createRange();
    range.selectNodeContents($("handoff"));
    let s = getSelection();
    s.removeAllRanges();
    s.addRange(range);
    $("status").textContent = "请手动复制已选中的接续说明。";
  }
};
$("transfer").onclick = async () => {
  if (!current || busy || $("shareMode").checked) return;
  busy = true;
  $("shareMode").disabled = $("transfer").disabled = true;
  $("transferStatus").textContent = "正在绑定归档与接续记录…";
  try {
    let ctx = Object.fromEntries(CONTEXT_FIELDS.map((k) => [k, $("ctx-" + k).value]));
    let t = await makeTransfer(sourceFiles, current, ctx);
    download(t.zip, "application/zip", "lifeboat-transfer.zip");
    $("transferStatus").textContent =
      "迁移包已生成。可在“检查与备份”中直接打开。分享前请解压并审查接续文本。";
  } catch (e) {
    $("transferStatus").textContent = "导出失败：" + e.message;
  } finally {
    busy = false;
    $("shareMode").disabled = $("transfer").disabled = false;
  }
};
let comparisonReport = null;
for (const [input, label] of [
  ["compareOld", "compareOldName"],
  ["compareNew", "compareNewName"],
])
  $(input).addEventListener("change", () => {
    $(label).textContent = $(input).files[0]?.name || "未选择";
    comparisonReport = null;
    $("compareExport").disabled = true;
    $("comparison").hidden = true;
    $("compareResult").classList.add("hidden");
    $("compareStatus").textContent = "";
  });
$("compareRun").onclick = async () => {
  if (busy) return;
  const a = $("compareOld").files[0],
    b = $("compareNew").files[0];
  comparisonReport = null;
  $("compareExport").disabled = true;
  $("compareResult").classList.add("hidden");
  $("comparison").hidden = true;
  if (!a || !b) {
    $("compareStatus").textContent = "请选择两个救生包";
    return;
  }
  busy = true;
  $("compareRun").disabled = true;
  $("compareOld").disabled = true;
  $("compareNew").disabled = true;
  try {
    $("compareStatus").textContent = "校验旧版…";
    const old = await snapshotForCompare(a);
    $("compareStatus").textContent = "校验新版…";
    const next = await snapshotForCompare(b);
    comparisonReport = compareSnapshots(old, next);
    const r = comparisonReport;
    renderChanges(r);
    $("compareResult").textContent = JSON.stringify(
      {
        ...r,
        changes: r.changes.slice(0, 80),
        risks: r.risks.slice(0, 80),
        dependencyChanges: r.dependencyChanges.slice(0, 80),
        renameCandidates: r.renameCandidates.slice(0, 80),
      },
      null,
      2,
    );
    $("compareResult").classList.remove("hidden");
    $("compareStatus").textContent =
      `两个归档完整性已校验。未改变 ${r.counts.unchanged} 个，新增 ${r.counts.added} 个，修改 ${r.counts.modified} 个，缺失 ${r.counts.absent} 个。排除项见下方报告。每类最多预览 80 条，导出可查看完整结果。未执行项目。`;
    $("compareExport").disabled = false;
  } catch (e) {
    $("compareStatus").textContent = "比较失败：" + e.message;
  } finally {
    busy = false;
    $("compareRun").disabled = false;
    $("compareOld").disabled = false;
    $("compareNew").disabled = false;
  }
};
$("compareExport").onclick = () => {
  if (comparisonReport)
    download(
      JSON.stringify(comparisonReport, null, 2),
      "application/json",
      "lifeboat-comparison.json",
    );
};
