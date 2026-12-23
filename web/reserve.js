// Use the same framing and encoded names for both uncompressed choices.
function storedBundleSize(meta, files) {
  return (
    22 +
    76 +
    2 * "lifeboat.json".length +
    meta.length +
    files.reduce((n, f) => n + 76 + 2 * enc.encode("project/" + f.path).length + f.bytes, 0)
  );
}

// An additional private bundle that protects every content key occurring
// in only one distinct logical source. See tools/protection.py for the SDK.
async function prepareReserve(target, archives, donors, plan) {
  if (
    plan.schema !== "lifeboat.rescue.v1" ||
    plan.status !== "ready" ||
    plan.survives_any_one_source_loss ||
    archives.length >= MAX_SOURCES
  )
    return null;
  const counts = new Map(),
    roots = new Set();
  const distinct = new Map(donors.map((d) => [d.summary.files_id, d]));
  for (const d of distinct.values()) {
    const keys = new Set();
    for (const file of d.data.files) {
      roots.add(file.path.split("/")[0]);
      keys.add(contentKey(file));
    }
    for (const key of keys) counts.set(key, (counts.get(key) || 0) + 1);
  }
  const wanted = new Map();
  let exposed = 0;
  target.data.files.forEach((file, i) => {
    const key = contentKey(file);
    if (counts.get(key) === 1) {
      exposed++;
      wanted.set(key, { file, choice: plan.mapping[i] });
    }
  });
  let index = 0;
  while (roots.has("lifeboat-reserve-" + index)) index++;
  const unique = [...wanted.values()].sort(
    (a, b) => a.file.bytes - b.file.bytes || comparePath(a.file.sha256, b.file.sha256),
  );
  const files = unique.map(({ file }, n) => ({
    path: "lifeboat-reserve-" + index + "/" + String(n).padStart(4, "0") + ".bin",
    bytes: file.bytes,
    sha256: file.sha256,
  }));
  const manifest = {
    schema: "lifeboat.bundle.v1",
    name: "Lifeboat reserve (partial, use with the original inventory)",
    sensitiveFilesIncluded: true,
    files,
    omitted: [],
  };
  const expected = await referenceFromBundle(manifest);
  const meta = enc.encode(JSON.stringify(manifest));
  // Stored ZIP entries have a 30-byte local header and a 46-byte directory
  // entry. Both include the name. Our writer has no extra fields or comments.
  const size = storedBundleSize(meta, files);
  if (
    archives.reduce((n, f) => n + f.size, size) > 2 * MAXBUNDLE ||
    donors.reduce((n, d) => n + d.summary.bytes, expected.summary.bytes) > 2 * MAXTOTAL
  )
    return null;
  const fullMeta = recoveryMetadata(target);
  const fullSize = storedBundleSize(fullMeta, target.data.files);
  return {
    expected,
    meta,
    size,
    exposed,
    fullSize: fullMeta.length <= META_LIMIT && fullSize <= MAXBUNDLE ? fullSize : null,
    mapping: unique.map((e) => e.choice),
  };
}

async function buildReserve(target, archives, expected, preview, spec, progress) {
  if (!spec || preview.schema !== "lifeboat.rescue.v1") throw Error("此恢复计划无法生成备用包。");
  const { recovered, report, sources } = await recheckSelection(
    target,
    archives,
    expected,
    preview,
    progress,
    spec.mapping,
  );
  const checked = await prepareReserve(target, archives, sources, report);
  if (!checked || checked.expected.summary.inventory_id !== spec.expected.summary.inventory_id)
    throw Error("原备份已经改变，请重新检查。");
  const zip = writeZip([
    { path: "lifeboat.json", bytes: checked.meta },
    ...checked.mapping.map((m, i) => ({
      path: "project/" + checked.expected.data.files[i].path,
      bytes: recovered.get(m.source).get(m.path),
    })),
  ]);
  recovered.clear();
  const verified = await inspectDonor(zip, MAXTOTAL);
  const groups = new Map(sources.map((s) => [s.summary.files_id, s]));
  if (
    groups.has(verified.summary.files_id) ||
    verified.summary.inventory_id !== checked.expected.summary.inventory_id ||
    zip.size !== checked.size
  )
    throw Error("备用包复核失败。");
  groups.set(verified.summary.files_id, verified);
  for (const id of groups.keys()) {
    const left = [...groups.values()].filter((s) => s.summary.files_id !== id);
    if ((await solveRecovery(target, left)).status !== "ready")
      throw Error("缺少一份备份时仍无法恢复。");
  }
  return { zip, trials: groups.size };
}
