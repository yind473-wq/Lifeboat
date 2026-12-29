// An independent, opt-in file allowlist. No manifest, context or project label goes in this ZIP.
const selectedPaths = new Set();
const sharePageSize = 20;
let eligiblePaths = [],
  sharePage = 0;

function resetSharing() {
  selectedPaths.clear();
  eligiblePaths = [];
  sharePage = 0;
  $("shareMode").checked = $("selectedOnly").checked = false;
  $("shareMode").disabled = false;
  $("shareQuery").value = $("shareStatus").textContent = "";
  $("shareRows").replaceChildren();
  $("sharePanel").hidden = true;
  $("fullTransfer").hidden = false;
  $("shareZip").disabled = true;
}
function shareSummary() {
  const count = selectedPaths.size;
  const outside = count - $("shareRows").querySelectorAll("input:checked").length;
  $("selectedCount").textContent =
    "已选 " +
    count +
    " 个文件，可选 " +
    eligiblePaths.length +
    " 个。" +
    (outside ? "其中 " + outside + " 个已选文件在本页以外。请用“只看已选”核对。" : "");
  $("shareZip").disabled = !count;
  $("shareClear").disabled = !count;
}
function filteredPaths() {
  const query = $("shareQuery").value.trim().toLowerCase();
  const selected = $("selectedOnly").checked;
  return eligiblePaths.filter(
    (name) => (!selected || selectedPaths.has(name)) && name.toLowerCase().includes(query),
  );
}
function showSharePaths() {
  const remaining = filteredPaths();
  const pages = Math.ceil(remaining.length / sharePageSize);
  sharePage = Math.max(0, Math.min(sharePage, pages - 1));
  const start = sharePage * sharePageSize;
  const rows = $("shareRows");
  rows.replaceChildren();
  for (const path of remaining.slice(start, start + sharePageSize)) {
    const row = document.createElement("label");
    const item = document.createElement("input");
    item.type = "checkbox";
    item.autocomplete = "off";
    item.checked = selectedPaths.has(path);
    item.onchange = () => {
      $("shareStatus").textContent = "";
      if (item.checked) selectedPaths.add(path);
      else selectedPaths.delete(path);
      shareSummary();
      if ($("selectedOnly").checked) {
        const index = [...rows.children].indexOf(row);
        showSharePaths();
        const next = rows.children[Math.min(index, rows.children.length - 1)];
        (next?.firstChild || $("selectedOnly")).focus();
      }
    };
    const name = document.createElement("bdi");
    name.textContent = path.replace(
      /[\u061c\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g,
      (c) => "[U+" + c.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0") + "]",
    );
    row.append(item, name);
    rows.append(row);
  }
  rows.scrollTop = 0;
  $("sharePage").textContent = !pages
    ? "没有符合条件的文件"
    : "第 " + (sharePage + 1) + " / " + pages + " 页";
  $("sharePage").parentElement.hidden = pages === 1;
  $("sharePrev").disabled = sharePage === 0;
  $("shareNext").disabled = sharePage + 1 >= pages;
  $("sharePrev").hidden = $("shareNext").hidden = pages <= 1;
  shareSummary();
}
$("shareMode").onchange = () => {
  if (!current || !$("shareMode").checked) {
    resetSharing();
    return;
  }
  $("sharePanel").hidden = false;
  $("fullTransfer").hidden = true;
  eligiblePaths = planPack(sourceFiles, current, false, { sharing: true })
    .keep.map((f) => f.path)
    .sort(comparePath);
  showSharePaths();
};
$("shareQuery").oninput = () => {
  sharePage = 0;
  showSharePaths();
};
$("selectedOnly").onchange = () => {
  sharePage = 0;
  $("shareQuery").value = "";
  showSharePaths();
};
$("sharePrev").onclick = () => {
  sharePage--;
  showSharePaths();
};
$("shareNext").onclick = () => {
  sharePage++;
  showSharePaths();
};
$("shareClear").onclick = () => {
  selectedPaths.clear();
  $("shareStatus").textContent = "";
  $("selectedOnly").checked = false;
  $("shareQuery").value = "";
  sharePage = 0;
  showSharePaths();
};
$("shareZip").onclick = async () => {
  if (busy || !current || !$("shareMode").checked || !selectedPaths.size) return;
  busy = true;
  $("shareMode").disabled = $("shareControls").disabled = true;
  $("shareStatus").textContent = "正在逐项核对所选路径和文件内容…";
  try {
    const zip = await verifiedSelection(sourceFiles, current, new Set(selectedPaths));
    download(zip, "application/zip", "shared-files.zip");
    $("shareStatus").textContent =
      "已复核 " + selectedPaths.size + " 个文件。分享前请再次检查内容。";
  } catch (error) {
    $("shareStatus").textContent = "没有生成分享包。" + error.message;
  } finally {
    busy = false;
    $("shareMode").disabled = $("shareControls").disabled = false;
  }
};
