// All user-controlled text goes through textContent. There is no persistence.
const navLinks = [...document.querySelectorAll("#tools a")];
function selectView(scroll) {
  const requested = location.hash;
  const view = navLinks.find((link) => link.hash === requested) || navLinks[0];
  for (const link of navLinks) {
    const active = link === view;
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
    $(link.hash.slice(1)).hidden = !active;
  }
  if (scroll && requested === view.hash) $("tools").scrollIntoView({ block: "start" });
}
selectView(false);
window.addEventListener("hashchange", () => selectView(true));
$("openGuide").onclick = () => $("guide").showModal();
$("closeGuide").onclick = () => $("guide").close();

function listItem(container, key, value) {
  const row = document.createElement("li");
  const name = document.createElement("span");
  name.textContent = key;
  const label = document.createElement("span");
  label.textContent = value;
  row.append(name, label);
  $(container).append(row);
  return row;
}

function renderChanges(report) {
  const labels = {
    absent: "未找到",
    modified: "内容已变",
    added: "新增",
    "omission-reported": "新版排除",
    "previous-omission-reported": "旧版排除",
  };
  $("changes").replaceChildren();
  for (const c of report.changes.slice(0, 80)) listItem("changes", c.path, labels[c.status]);
  if (!report.changes.length) listItem("changes", "已归档文件", "没有变化");
  $("comparison").hidden = false;
}

// The saved reference always belongs to the last successfully verified artifact.
let record = null;
function setRecord(value, original = false, envelope = null) {
  resetCompact(original ? envelope : null);
  record = value;
  $("inventoryId").textContent = record?.summary.inventory_id || "";
  $("record").hidden = !record;
  $("recordStatus").textContent = "";
  $("recordLabel").textContent = original ? "原救生包的恢复清单" : "新救生包的恢复清单";
  if (record) {
    const parent = original ? $("exactRestore") : $("save");
    parent.insertBefore($("record"), original ? null : $("save").lastElementChild);
  }
}
$("inventory").onclick = () => {
  if (!record || busy) return;
  download(JSON.stringify(record.data) + "\n", "application/json", "inventory.json");
  $("recordStatus").textContent = "清单已生成。请再把编号单独保存。";
};
$("copyPin").onclick = async () => {
  if (!record || busy) return;
  const snapshot = record;
  let message;
  try {
    await navigator.clipboard.writeText(snapshot.summary.inventory_id);
    message = "已复制清单编号。";
  } catch {
    if (record !== snapshot) return;
    const selection = getSelection();
    selection.selectAllChildren($("inventoryId"));
    message = "已选中编号，请手动复制。";
  }
  if (snapshot === record) $("recordStatus").textContent = message;
};

let referenceFile = null,
  archives = [],
  example = null,
  preview = null;
function invalidateRecovery() {
  preview = null;
  $("reserveCard").hidden = $("reserveDownload").disabled = true;
  $("reserveStatus").textContent = "";
  $("reservePinBox").hidden = true;
  $("reserveId").textContent = "";
  $("coverage").hidden = true;
  $("rescue").classList.remove("active-work");
  $("rescueDownload").disabled = true;
  $("rescueExport").disabled = true;
  $("rescueStatus").textContent = "";
  $("recoveryAction").textContent = "";
  $("mapping").replaceChildren();
  $("loss").replaceChildren();
}
function redrawSelections() {
  invalidateRecovery();
  const salvage = $("salvageMode").checked;
  $("salvageHint").hidden = !salvage;
  $("donorLabel").textContent = salvage ? "添加 ZIP 或救生包" : "添加救生包";
  $("expected").required = salvage;
  $("expected").placeholder = salvage
    ? "检查前需输入 64 位清单编号"
    : "检查时可留空，下载恢复包前需核对";
  $("referenceName").textContent = example ? "练习清单" : referenceFile?.name || "inventory.json";
  $("donorCount").textContent = archives.length
    ? "已添加 " + archives.length + " 份"
    : salvage
      ? "可分次添加 1 至 8 份备份"
      : "可分次添加 1 至 8 个 .lifeboat";
  $("donorList").replaceChildren();
  for (const [index, file] of archives.entries()) {
    const row = listItem("donorList", file.name, "");
    const remove = document.createElement("button");
    remove.textContent = "移除";
    remove.className = "text";
    remove.setAttribute("aria-label", "移除 " + file.name);
    remove.onclick = () => {
      if (busy) return;
      archives.splice(index, 1);
      redrawSelections();
    };
    row.lastChild.replaceWith(remove);
  }
}
function resetRecovery() {
  referenceFile = null;
  example = null;
  archives = [];
  $("reference").value = $("donors").value = $("expected").value = "";
  $("expected").readOnly = false;
  $("salvageMode").checked = false;
  redrawSelections();
}
$("salvageMode").onchange = () => {
  if (busy) return;
  const mode = $("salvageMode").checked;
  if (example) resetRecovery();
  $("salvageMode").checked = mode;
  redrawSelections();
};
$("resetRescue").onclick = () => {
  if (!busy) resetRecovery();
};
$("reference").onchange = (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file || busy) return;
  if (example) resetRecovery();
  referenceFile = file;
  $("expected").value = "";
  redrawSelections();
};
$("donors").onchange = (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  if (!files.length || busy) return;
  if (example) resetRecovery();
  invalidateRecovery();
  if (archives.length + files.length > MAX_SOURCES) {
    $("rescueStatus").textContent = "最多 8 份。没有添加本次选择，请先移除多余的备份。";
    return;
  }
  archives.push(...files);
  redrawSelections();
};
function expectedPin() {
  return $("expected").value.trim().toLowerCase();
}
function updateGate() {
  if (!preview) return;
  const checked = expectedPin() === preview.target.summary.inventory_id;
  if (!checked && preview.report.schema === "lifeboat.salvage.v1") {
    invalidateRecovery();
    $("rescueStatus").textContent = "编号已修改，请重新检查备份。";
    return;
  }
  const complete = preview.report.status !== "incomplete";
  const button = $("rescueDownload");
  button.disabled = busy || !complete || !checked;
  button.hidden = !complete;
  $("reserveDownload").disabled = busy || !preview.reserve || !checked;
  $("recoveryAction").textContent = !complete
    ? "请补充其他备份后再检查。"
    : !checked
      ? expectedPin()
        ? "清单编号不匹配，无法下载。"
        : "请输入单独保存的清单编号后再下载。"
      : "编号吻合。复核所有输入和输出后，将生成新的 recovered.lifeboat。";
  if (!checked && preview.report.status === "recovered") {
    preview.report.status = "ready";
    delete preview.report.readback;
  }
  preview.report.pin_checked = checked;
}
$("expected").oninput = updateGate;
function progressText(i, total) {
  $("rescueStatus").textContent = "正在校验第 " + i + " / " + total + " 份备份…";
}
function showRecovery(target, report, donorIds, reserve) {
  const { counts: c } = report,
    complete = report.status === "ready";
  preview = { target, report, reserve };
  $("reserveCard").hidden = !reserve;
  if (reserve) {
    $("reserveInfo").textContent =
      reserve.exposed +
      " 个文件仅在一份备份中可用。单独保存 " +
      reserve.expected.summary.files +
      " 份不同内容，备用包共 " +
      reserve.size.toLocaleString("zh-CN") +
      " 字节。" +
      (reserve.fullSize
        ? "同样未压缩的完整恢复包共 " +
          reserve.fullSize.toLocaleString("zh-CN") +
          " 字节。" +
          (reserve.size >= reserve.fullSize
            ? "备用包没有更小，建议另存一份完整恢复包。"
            : "备用包节省 " + (reserve.fullSize - reserve.size).toLocaleString("zh-CN") + " 字节。")
        : "");
  }
  $("coverageTitle").textContent =
    "可找回 " + report.available_files + " / " + report.target.files + " 个文件";
  const scoped = target.data.omitted.some((f) => f.reason === "outside-selected-scope");
  $("coverageTag").textContent = complete ? (scoped ? "选定组件已齐全" : "文件已齐全") : "还需补充";
  $("coverageTag").classList.toggle("warn", !complete);
  $("progress").max = report.target.files;
  $("progress").value = report.available_files;
  $("recoverySummary").textContent =
    "原路径匹配 " +
    c.same_path +
    " 个，换路径找回 " +
    c.remapped +
    " 个，同名未匹配 " +
    c.different +
    " 个，缺失 " +
    c.missing +
    " 个。原清单另有 " +
    report.target.omitted +
    " 个排除项。";
  if (scoped) $("recoverySummary").textContent += "本次只恢复选定组件，其余项目文件不在此清单内。";
  $("salvageSummary").hidden = !report.entries;
  if (report.entries) {
    const e = report.entries;
    $("salvageSummary").textContent =
      "抢救模式仅核对清单中的内容，原备份完整性未经确认。匹配 " +
      e.matched +
      " 项，无法读取 " +
      e.unreadable +
      " 项，内容不符 " +
      e.wrong_content +
      " 项，长度不符 " +
      e.skipped_length +
      " 项。";
  }
  $("lossSummary").textContent =
    "至少需要 " +
    report.minimum_sources_for_available +
    " 份备份才能找回现有内容。" +
    (complete
      ? report.survives_any_one_source_loss
        ? "失去任一份不同的备份，仍能恢复全部文件。"
        : "存在只有一份备份能提供的内容。"
      : "");
  const states = {
    same_path: "原件一致",
    remapped: "取自其他路径",
    missing: "未找到",
    different: "同名未匹配",
  };
  for (const m of [...report.mapping].sort(rank)) {
    if ($("mapping").childElementCount >= 80) break;
    listItem("mapping", m.target, m.state === "remapped" ? "取自 " + m.path : states[m.state]);
  }
  function rank(a, b) {
    const order = { missing: 0, different: 1, remapped: 2, same_path: 3 };
    return order[a.state] - order[b.state];
  }
  if (report.mapping.length > 80) listItem("mapping", "预览前 80 个文件", "优先显示未找回的内容");
  for (const source of report.sources) {
    const names = archives.filter((_, i) => donorIds[i] === source.files_id).map((f) => f.name);
    listItem("loss", names.join("、"), "会再少 " + source.exclusive + " 个文件");
  }
  $("addExample").hidden = !(example && archives.length === 1 && !complete);
  $("rescueExport").disabled = false;
  $("coverage").hidden = false;
  $("rescue").classList.add("active-work");
  $("rescueStatus").textContent = report.entries
    ? "已按清单逐项查找，原备份完整性未经确认。"
    : complete
      ? "已校验全部输入，可找回所有归档文件。"
      : "已校验全部输入，仍有文件未找回。";
}
async function runRecovery(mode = "plan") {
  if (busy) return;
  if (mode === "download" && (!preview || $("rescueDownload").disabled)) return;
  if (mode === "reserve" && (!preview || $("reserveDownload").disabled)) return;
  busy = true;
  const controls = [
    ...document.querySelectorAll(
      "#rescue input, #rescue button:not(#rescueDownload):not(#rescueExport)",
    ),
  ];
  for (const el of controls) el.disabled = true;
  $("rescueDownload").disabled = $("rescueExport").disabled = true;
  let saved = false;
  try {
    if (mode === "reserve") {
      if (!confirm("备用包包含未加密的原始文件内容。确定保存在另一处私人存储中？")) return;
      const result = await buildReserve(
        preview.target,
        archives,
        expectedPin(),
        { ...preview.report, status: "ready" },
        preview.reserve,
        progressText,
      );
      download(result.zip, "application/zip", "reserve.lifeboat");
      $("reserveId").textContent = preview.reserve.expected.summary.inventory_id;
      $("reservePinBox").hidden = false;
      $("reserveStatus").textContent =
        "备用包复核通过。模拟逐份丢失，" +
        result.trials +
        " 种情况下仍可找回全部文件。请将其单独保存。";
      $("rescueStatus").textContent = "备用包已生成。";
      return;
    }
    if (mode === "download") {
      if (
        preview.target.data.sensitiveFilesIncluded &&
        !confirm("原清单可能包含凭据。恢复包未加密，确定仅用于私人恢复？")
      )
        return;
      const result = await rebuildRecovery(
        preview.target,
        archives,
        expectedPin(),
        { ...preview.report, status: "ready" },
        progressText,
      );
      download(result.zip, "application/zip", "recovered.lifeboat");
      preview.report = result.report;
      $("rescueStatus").textContent = "恢复包已生成，全部文件复核通过。";
      saved = true;
      return;
    }
    invalidateRecovery();
    if (mode === "example") {
      resetRecovery();
      example = await recoveryExample();
      $("expected").value = example.expected;
      $("expected").readOnly = true;
      archives = example.archives.slice(0, 1);
      redrawSelections();
    } else if (mode === "add") {
      archives = example.archives.slice();
      redrawSelections();
    }
    const target = example?.target || (await readReference(referenceFile));
    let donors;
    const plan = await planRecovery(target, archives, expectedPin(), {
      progress: progressText,
      onSources: (values) => {
        donors = values;
      },
      salvage: $("salvageMode").checked,
    });
    const reserve = await prepareReserve(target, archives, donors, plan);
    showRecovery(
      target,
      plan,
      donors.map((d) => d.summary.files_id),
      reserve,
    );
    if (!$("rescue").hidden) $("coverage").scrollIntoView({ block: "nearest" });
  } catch (error) {
    invalidateRecovery();
    $("rescueStatus").textContent = "检查未通过。" + error.message;
  } finally {
    busy = false;
    for (const el of controls) el.disabled = false;
    $("rescueExport").disabled = !preview;
    updateGate();
    if (saved)
      $("recoveryAction").textContent =
        "已生成 recovered.lifeboat。可在“检查与备份”中导入，原样恢复为普通 ZIP。";
  }
}
$("rescueRun").onclick = () => runRecovery();
$("rescueDemo").onclick = () => runRecovery("example");
$("addExample").onclick = () => runRecovery("add");
$("reserveDownload").onclick = () => runRecovery("reserve");
$("rescueDownload").onclick = () => runRecovery("download");
$("rescueExport").onclick = () => {
  if (!preview || busy) return;
  const report = { ...preview.report };
  delete report.mapping; // aggregate evidence only, like the CLI default
  download(JSON.stringify(report, null, 2), "application/json", "lifeboat-rescue.json");
};
