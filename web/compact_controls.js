// Avoid retaining a second archive after download, cancellation or changing projects.
let compactOriginal = null,
  compactPreview = null;
function clearCompact() {
  compactPreview = null;
  $("compactChoice").hidden = true;
  $("compactPin").value = "";
  $("compactDownload").disabled = true;
  $("compactFeedback").textContent = "";
  $("compactStatus").textContent = "";
}
function resetCompact(original) {
  clearCompact();
  compactOriginal = original;
  $("compactPanel").open = false;
  $("compactPanel").hidden = !original;
  $("compactMeasure").disabled = !!original && !compressionAvailable();
  if ($("compactMeasure").disabled)
    $("compactStatus").textContent =
      "此浏览器当前不支持压缩副本。可在电脑上使用 lifeboat compact。";
}
function checkCompactPin() {
  const pin = $("compactPin").value.trim().toLowerCase();
  const matches =
    !!compactPreview &&
    !!record &&
    pin === record.summary.inventory_id &&
    compactPreview.id === pin;
  $("compactDownload").disabled = !matches;
  $("compactFeedback").textContent = matches
    ? "编号一致。请把未加密的副本存到私人位置。"
    : pin
      ? "编号不符。请核对这份救生包的 64 位编号。"
      : "请使用从可信位置单独保存的编号。";
  return matches;
}
$("compactPin").oninput = checkCompactPin;
$("compactClear").onclick = () => {
  clearCompact();
  $("compactMeasure").focus();
};
$("compactMeasure").onclick = async () => {
  if (busy || !record || !compactOriginal) return;
  clearCompact();
  const selected = record,
    original = compactOriginal;
  busy = $("compactMeasure").disabled = true;
  const status = (text) => {
    $("compactStatus").textContent = text;
  };
  status("正在本地试算。原件保持不变…");
  try {
    const zip = await compactCopy(original, sourceFiles, status);
    if (selected !== record || original !== compactOriginal) return;
    if (!zip) {
      status("压缩后没有变小，保留原件即可。");
      return;
    }
    compactPreview = { id: selected.summary.inventory_id, zip };
    const format = (n) => n.toLocaleString("zh-CN");
    status(
      "逐项复核通过。原件 " +
        format(original.size) +
        " 字节，副本 " +
        format(zip.size) +
        " 字节，可节省 " +
        format(original.size - zip.size) +
        " 字节。",
    );
    $("compactChoice").hidden = false;
    checkCompactPin();
  } catch {
    clearCompact();
    status("无法生成或逐项复核压缩副本。原件未变，请改用电脑命令行。");
  } finally {
    busy = $("compactMeasure").disabled = false;
  }
};
$("compactDownload").onclick = () => {
  if (busy || !compactPreview || !checkCompactPin()) return;
  if (!confirm("副本保留全部原始内容，未加密。确认下载到私人位置？")) return;
  try {
    download(compactPreview.zip, "application/zip", "compact.lifeboat");
    clearCompact();
    $("compactStatus").textContent = "已请求下载。请保留原件，重新导入副本核对编号。";
    $("compactMeasure").focus();
  } catch {
    $("compactFeedback").textContent = "无法启动下载，请重试。";
  }
};
