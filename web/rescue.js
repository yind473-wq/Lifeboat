// Offline recovery protocol. Keep interoperability vectors in tests/rescue.test.cjs
// aligned with tools/inventory.py and tools/recovery.py.
const INVENTORY = "lifeboat.inventory.v1";
const MAX_SOURCES = 8;
const exactKeys = (value, keys) =>
  value !== null &&
  typeof value === "object" &&
  !Array.isArray(value) &&
  Object.keys(value).length === keys.length &&
  keys.every((k) => Object.hasOwn(value, k));
const fingerprint = (value) => sha256(enc.encode(JSON.stringify(value)));
const contentKey = (file) => file.bytes + "/" + file.sha256;

function comparePath(a, b) {
  // JS normally compares UTF-16 code units. The protocol orders Unicode scalars.
  for (let i = 0; i < Math.min(a.length, b.length); ) {
    const x = a.codePointAt(i),
      y = b.codePointAt(i);
    if (x !== y) return x - y;
    i += x > 0xffff ? 2 : 1;
  }
  return a.length - b.length;
}

async function reference(data) {
  if (
    !exactKeys(data, ["schema", "sensitiveFilesIncluded", "files", "omitted"]) ||
    data.schema !== INVENTORY ||
    typeof data.sensitiveFilesIncluded !== "boolean" ||
    !Array.isArray(data.files) ||
    !Array.isArray(data.omitted) ||
    !data.files.length ||
    data.files.length > MAXCOUNT ||
    data.omitted.length > MAXCOUNT
  )
    throw Error("请选择单独保存的恢复清单 inventory.json。");
  const files = data.files
    .map((f) => {
      if (
        !exactKeys(f, ["path", "bytes", "sha256"]) ||
        !Number.isSafeInteger(f.bytes) ||
        f.bytes < 0 ||
        f.bytes > MAXTOTAL ||
        typeof f.sha256 !== "string" ||
        !/^[a-f0-9]{64}$/.test(f.sha256)
      )
        throw Error("恢复清单里的文件记录无效。");
      return { path: safePath(f.path), bytes: f.bytes, sha256: f.sha256 };
    })
    .sort((a, b) => comparePath(a.path, b.path));
  const omitted = data.omitted
    .map((f) => {
      if (
        !exactKeys(f, ["path", "bytes", "reason"]) ||
        !Number.isSafeInteger(f.bytes) ||
        f.bytes < 0 ||
        typeof f.reason !== "string" ||
        !/^[a-z0-9-]{1,64}$/.test(f.reason)
      )
        throw Error("恢复清单里的排除记录无效。");
      return { path: safePath(f.path), bytes: f.bytes, reason: f.reason };
    })
    .sort((a, b) => comparePath(a.path, b.path));
  checkPaths(files.map((f) => "project/" + f.path));
  checkPaths([...files, ...omitted].map((f) => f.path));
  const bytes = files.reduce((n, f) => n + f.bytes, 0);
  const sensitiveFilesIncluded = data.sensitiveFilesIncluded;
  const normalized = { schema: INVENTORY, sensitiveFilesIncluded, files, omitted };
  if (bytes > MAXTOTAL || enc.encode(JSON.stringify(normalized) + "\n").length > META_LIMIT)
    throw Error("恢复清单超过容量限制。");
  const rows = files.map((f) => [f.path, f.bytes, f.sha256]);
  const files_id = await fingerprint(["lifeboat.files.v1", rows]);
  const inventory_id = await fingerprint([
    INVENTORY,
    sensitiveFilesIncluded,
    rows,
    omitted.map((f) => [f.path, f.bytes, f.reason]),
  ]);
  const summary = {
    inventory_id,
    files_id,
    files: files.length,
    bytes,
    omitted: omitted.length,
    sensitive_files_included: sensitiveFilesIncluded,
  };
  return { data: normalized, summary };
}

function referenceFromBundle(manifest) {
  return reference({
    schema: INVENTORY,
    sensitiveFilesIncluded: manifest.sensitiveFilesIncluded !== false,
    files: manifest.files.map(({ path, bytes, sha256 }) => ({ path, bytes, sha256 })),
    omitted: manifest.omitted,
  });
}

async function readReference(file) {
  if (!file || file.size > META_LIMIT) throw Error("请选择不超过 8 MiB 的恢复清单。");
  return reference(strictManifest(new Uint8Array(await file.arrayBuffer())));
}

function chooseCover(masks, sizes) {
  let best = null;
  const required = [...new Set(masks)].filter(Boolean);
  for (let bits = 0; bits < 1 << sizes.length; bits++) {
    if (required.some((mask) => !(mask & bits))) continue;
    const selected = [];
    let bytes = 0;
    for (let i = 0; i < sizes.length; i++)
      if (bits & (1 << i)) {
        selected.push(i);
        bytes += sizes[i];
      }
    if (
      !best ||
      selected.length < best.selected.length ||
      (selected.length === best.selected.length &&
        (bytes < best.bytes ||
          (bytes === best.bytes && selected.join("") < best.selected.join(""))))
    )
      best = { selected, bytes };
  }
  return best.selected;
}

async function solveRecovery(target, donors, names = new Set()) {
  if (!donors.length || donors.length > MAX_SOURCES) throw Error("请提供 1 到 8 个救生包。");
  const unique = new Map(donors.map((inv) => [inv.summary.files_id, inv]));
  const ids = [...unique.keys()].sort();
  const masks = new Map();
  const index = ids.map((id, i) => {
    const byPath = new Map(),
      byContent = new Map();
    for (const f of unique.get(id).data.files) {
      const key = contentKey(f);
      masks.set(key, (masks.get(key) || 0) | (1 << i));
      if (!byContent.has(key)) byContent.set(key, f);
      byPath.set(f.path, key);
      names.add(f.path);
    }
    return { byPath, byContent };
  });
  const coverage = target.data.files.map((f) => masks.get(contentKey(f)) || 0);
  const selected = chooseCover(
    coverage,
    ids.map((id) => unique.get(id).summary.bytes),
  );
  const counts = { same_path: 0, remapped: 0, different: 0, missing: 0 };
  let available_bytes = 0;
  const mapping = target.data.files.map((f, j) => {
    const mask = coverage[j],
      key = contentKey(f);
    let state,
      source = null,
      path = null;
    if (mask) {
      const same = selected.find((i) => index[i].byPath.get(f.path) === key);
      const chosen = same ?? selected.find((i) => mask & (1 << i));
      source = ids[chosen];
      path = same === undefined ? index[chosen].byContent.get(key).path : f.path;
      state = same === undefined ? "remapped" : "same_path";
      available_bytes += f.bytes;
    } else state = names.has(f.path) ? "different" : "missing";
    counts[state]++;
    return { target: f.path, source, path, state };
  });
  const sources = ids.map((files_id, i) => {
    const { files, bytes } = unique.get(files_id).summary;
    return {
      files_id,
      files,
      bytes,
      selected: selected.includes(i),
      exclusive: coverage.filter((mask) => mask === 1 << i).length,
      matches_inventory_files: files_id === target.summary.files_id,
    };
  });
  const complete = !counts.missing && !counts.different;
  const plan_id = await fingerprint([
    "lifeboat.plan.v1",
    target.summary.inventory_id,
    ids,
    mapping.map((m) => [m.target, m.source, m.path]),
  ]);
  return {
    schema: "lifeboat.rescue.v1",
    execution: "not-run",
    authenticity: "not-established",
    status: complete ? "ready" : "incomplete",
    target: target.summary,
    plan_id,
    sources,
    inputs: donors.length,
    minimum_sources_for_available: selected.length,
    survives_any_one_source_loss: complete && !sources.some((s) => s.exclusive),
    counts,
    available_files: counts.same_path + counts.remapped,
    available_bytes,
    mapping,
  };
}

async function inspectDonor(file, remaining, collect) {
  const entries = await readZip(file, true, {
    binary: true,
    maxPayload: Math.min(remaining, MAXTOTAL),
  });
  if (!entries.some((f) => f.path === "lifeboat.json"))
    throw Error("请选 .lifeboat 救生包。普通 ZIP 需启用抢救模式，迁移包请先解压。");
  const { manifest, files } = await verifyBundle(entries, { binary: true });
  const donor = await referenceFromBundle(manifest);
  if (donor.summary.bytes > remaining) throw Error("解压后的备份总量超过 300 MiB。");
  if (collect) collect(donor.summary.files_id, files);
  return donor;
}

// Match only complete members against an independently pinned inventory.
// The donor's manifest is untrusted here and contributes no evidence.
async function inspectFragments(file, remaining, state, collect) {
  const all = await zipDirectory(file, true, Math.min(remaining, MAXTOTAL), true);
  const wrapped =
    all.some((f) => f.path === "lifeboat.json") &&
    all.every((f) => f.path === "lifeboat.json" || f.path.startsWith("project/"));
  if (wrapped && all.find((f) => f.path === "lifeboat.json").size > META_LIMIT)
    throw Error("清单过大。");
  const entries = wrapped ? all.filter((f) => f.path !== "lifeboat.json") : all;
  const pathOf = (f) => (wrapped ? f.path.slice("project/".length) : f.path);
  if (entries.length > MAXCOUNT) throw Error("文件过多。");
  checkPaths(entries.map(pathOf));
  const payload = entries.reduce((n, f) => n + f.size, 0);
  if (payload > Math.min(MAXTOTAL, remaining)) throw Error("备份解压体积超限。");
  const { wanted, observed, totals } = state;
  const files = [],
    selected = [];
  for (const member of entries) {
    const path = pathOf(member);
    observed.add(path);
    const hashes = wanted.get(member.size);
    if (!hashes) {
      totals.skipped_length++;
      continue;
    }
    const bytes = await readMember(member, true);
    if (!bytes) {
      totals.unreadable++;
      continue;
    }
    const digest = await sha256(bytes);
    if (!hashes.has(digest)) {
      totals.wrong_content++;
      continue;
    }
    totals.matched++;
    files.push({ path, bytes: member.size, sha256: digest });
    if (collect) selected.push({ path, bytes });
  }
  files.sort((a, b) => comparePath(a.path, b.path));
  const files_id = await fingerprint([
    "lifeboat.files.v1",
    files.map((f) => [f.path, f.bytes, f.sha256]),
  ]);
  if (collect) collect(files_id, selected);
  const summary = { files_id, files: files.length, bytes: files.reduce((n, f) => n + f.bytes, 0) };
  return { data: { files }, summary, payload };
}

async function planRecovery(
  target,
  archives,
  expected = "",
  { progress = () => {}, collect = null, salvage = false, onSources = null } = {},
) {
  if (salvage && !expected) throw Error("抢救模式必须先输入单独保存的清单编号。");
  if (expected && expected !== target.summary.inventory_id)
    throw Error("清单编号与单独保存的编号不一致。请重新确认清单来源。");
  if (archives.length < 1 || archives.length > MAX_SOURCES) throw Error("请提供 1 到 8 份备份。");
  if (archives.reduce((n, f) => n + f.size, 0) > 2 * MAXBUNDLE)
    throw Error("备份合计不能超过 320 MiB。");
  const donors = [];
  const state = {
    wanted: new Map(),
    observed: new Set(),
    totals: { matched: 0, unreadable: 0, wrong_content: 0, skipped_length: 0 },
  };
  if (salvage) {
    for (const f of target.data.files) {
      if (!state.wanted.has(f.bytes)) state.wanted.set(f.bytes, new Set());
      state.wanted.get(f.bytes).add(f.sha256);
    }
  }
  let remaining = 2 * MAXTOTAL;
  for (const file of archives) {
    progress(donors.length + 1, archives.length);
    const donor = salvage
      ? await inspectFragments(file, remaining, state, collect)
      : await inspectDonor(file, remaining, collect);
    // Charge the full size, including skipped/unreadable entries.
    remaining -= salvage ? donor.payload : donor.summary.bytes;
    donors.push(donor);
  }
  if (onSources) onSources(donors);
  const report = {
    ...(await solveRecovery(target, donors, state.observed)),
    pin_checked: Boolean(expected),
  };
  return salvage
    ? {
        ...report,
        schema: "lifeboat.salvage.v1",
        source_integrity: "not-established",
        selection: "pinned-whole-files-only",
        entries: state.totals,
      }
    : report;
}

async function recheckSelection(target, archives, expected, preview, progress, mapping) {
  if (!expected || target.summary.inventory_id !== expected || preview.status !== "ready")
    throw Error("恢复前需要内容齐全，并核对单独保存的清单编号。");
  const requests = new Map();
  for (const m of mapping) {
    if (!requests.has(m.source)) requests.set(m.source, new Set());
    requests.get(m.source).add(m.path);
  }
  const recovered = new Map();
  function collect(key, files) {
    if (!requests.has(key) || recovered.has(key)) return;
    const selected = new Map();
    for (const f of files) if (requests.get(key).has(f.path)) selected.set(f.path, f.bytes.slice()); // release an archive's backing buffer
    recovered.set(key, selected);
  }
  let sources;
  const report = await planRecovery(target, archives, expected, {
    progress,
    collect,
    salvage: preview.schema === "lifeboat.salvage.v1",
    onSources: (values) => {
      sources = values;
    },
  });
  if (report.plan_id !== preview.plan_id || report.status !== "ready")
    throw Error("备份内容已变化，请重新检查。");
  return { recovered, report, sources };
}

function recoveryMetadata(target) {
  const manifest = {
    schema: "lifeboat.bundle.v1",
    name: "Recovered project",
    sensitiveFilesIncluded: target.data.sensitiveFilesIncluded,
    files: target.data.files,
    omitted: target.data.omitted,
  };
  return enc.encode(JSON.stringify(manifest));
}

async function rebuildRecovery(target, archives, expected, preview, progress) {
  const { recovered, report } = await recheckSelection(
    target,
    archives,
    expected,
    preview,
    progress,
    preview.mapping,
  );
  const meta = recoveryMetadata(target);
  if (meta.length > META_LIMIT) throw Error("清单过大。");
  const zip = writeZip([
    { path: "lifeboat.json", bytes: meta },
    ...report.mapping.map((m) => ({
      path: "project/" + m.target,
      bytes: recovered.get(m.source).get(m.path),
    })),
  ]);
  recovered.clear();
  const checked = await inspectDonor(zip, MAXTOTAL);
  if (checked.summary.inventory_id !== expected) throw Error("恢复包复核失败，已停止下载。");
  return { zip, report: { ...report, status: "recovered", readback: "passed" } };
}

// Executable by the same pipeline as local files. No precomputed result is shown.
async function recoveryExample() {
  const project = {
    "index.html":
      '<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="style.css"><h1>已找回全部文件</h1>',
    "style.css": "body { background: #f4faf9; color: #006855; font: 18px system-ui; }",
    "README.md": "# Lifeboat\nOffline recovery exercise.\n",
    "notes/说明.txt": "两个不完整的副本组合成一份完整的项目。",
  };
  async function make(files, name) {
    const items = Object.entries(files).map(([path, text]) => entry(path, enc.encode(text)));
    const packed = await pack(items, scan(items, name), false);
    return new File([packed.zip], name, { type: "application/zip" });
  }
  const target = await inspectDonor(await make(project, "known.lifeboat"), MAXTOTAL);
  const a = await make(
    {
      "index.html": project["index.html"],
      "style.css": "/* stale */",
      "README.md": project["README.md"],
    },
    "recent.lifeboat",
  );
  const b = await make(
    { "legacy.css": project["style.css"], "notes/说明.txt": project["notes/说明.txt"] },
    "older.lifeboat",
  );
  return { target, archives: [a, b], expected: target.summary.inventory_id };
}
