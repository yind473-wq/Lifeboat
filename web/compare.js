// v0.6: compare verified snapshots without keeping their payloads in memory.
async function snapshotForCompare(file) {
  const entries = await readZip(file, true);
  if (!entries.some((entry) => entry.path === "lifeboat.json")) {
    if (entries.some((entry) => entry.path === "project.lifeboat"))
      throw Error("请先解压迁移包，再选择里面的 project.lifeboat。");
    throw Error(
      "这个压缩包缺少救生包清单。请选择“检查与备份”生成的 project.lifeboat，普通源码 ZIP 无法比较。有独立恢复清单时，可在“多包恢复”中启用抢救模式。",
    );
  }
  const v = await verifyBundle(entries);
  const omissions = new Set(
    v.manifest.omitted.map((x) => x && x.path).filter((x) => typeof x === "string"),
  );
  const deps = new Map(),
    unreadable = [];
  for (const f of v.files.filter((f) => /(^|\/)package\.json$/.test(f.path))) {
    try {
      if (f.text === null) throw Error();
      const p = JSON.parse(f.text);
      if (!p || typeof p !== "object" || Array.isArray(p)) throw Error();
      const values = new Map();
      for (const section of [
        "dependencies",
        "devDependencies",
        "peerDependencies",
        "optionalDependencies",
      ]) {
        const d = p[section];
        if (d === undefined) continue;
        if (!d || typeof d !== "object" || Array.isArray(d)) throw Error();
        for (const [name, version] of Object.entries(d)) {
          if (typeof version !== "string") throw Error();
          values.set(section + ":" + name, version);
        }
      }
      deps.set(f.path, values);
    } catch {
      unreadable.push(f.path);
    }
  }
  return {
    name: v.manifest.name,
    files: new Map(v.manifest.files.map((f) => [f.path, { sha256: f.sha256, bytes: f.bytes }])),
    omissions,
    deps,
    unreadable,
  };
}
function compareSnapshots(before, after) {
  const changes = [],
    removed = [],
    added = [],
    risks = [];
  let unchanged = 0;
  const lock = (p) =>
    /(^|\/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?|uv\.lock|poetry\.lock|Package\.resolved|gradle\.lockfile|Cargo\.lock|requirements\.txt)$/i.test(
      p,
    );
  const asset = (p) =>
    /\.(png|jpe?g|webp|gif|svg|avif|mp[34]|wav|ogg|mov|webm|woff2?|ttf|otf|glb|gltf)$/i.test(p);
  for (const [path, old] of before.files) {
    const next = after.files.get(path);
    if (!next) {
      const status = after.omissions.has(path) ? "omission-reported" : "absent";
      changes.push({ path, status, oldBytes: old.bytes });
      if (status === "absent") removed.push([path, old]);
      risks.push({
        path,
        kind:
          status === "omission-reported"
            ? "reported-omission"
            : asset(path)
              ? "asset-absent"
              : lock(path)
                ? "lockfile-absent"
                : "file-absent",
      });
    } else if (old.sha256 !== next.sha256) {
      changes.push({ path, status: "modified", oldBytes: old.bytes, newBytes: next.bytes });
      if (lock(path)) risks.push({ path, kind: "lockfile-modified" });
    } else unchanged++;
  }
  for (const [path, next] of after.files)
    if (!before.files.has(path)) {
      const status = before.omissions.has(path) ? "previous-omission-reported" : "added";
      changes.push({ path, status, newBytes: next.bytes });
      if (status === "added") added.push([path, next]);
    }
  const group = (rows) => {
    const m = new Map();
    for (const [p, f] of rows) {
      const k = f.sha256 + ":" + f.bytes;
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(p);
    }
    return m;
  };
  const oldGroup = group(removed),
    newGroup = group(added),
    renameCandidates = [];
  for (const [k, paths] of oldGroup) {
    const next = newGroup.get(k);
    if (paths.length === 1 && next?.length === 1)
      renameCandidates.push({ from: paths[0], to: next[0] });
  }
  const dependencyChanges = [];
  for (const [path, old] of before.deps) {
    const next = after.deps.get(path);
    if (!next) continue;
    for (const [key, version] of old) {
      if (!next.has(key)) dependencyChanges.push({ path, key, status: "removed" });
      else if (next.get(key) !== version)
        dependencyChanges.push({ path, key, status: "specification-changed" });
    }
    for (const key of next.keys())
      if (!old.has(key)) dependencyChanges.push({ path, key, status: "added" });
  }
  const counts = {
    unchanged,
    added: 0,
    modified: 0,
    absent: 0,
    "omission-reported": 0,
    "previous-omission-reported": 0,
  };
  for (const c of changes) counts[c.status]++;
  return {
    schema: "lifeboat.comparison.v1",
    before: before.name,
    after: after.name,
    integrity: "both-archives-verified",
    execution: "not-run",
    authenticity: "not-established",
    counts,
    changes,
    renameCandidates,
    dependencyChanges,
    unreadablePackageManifests: { before: before.unreadable, after: after.unreadable },
    risks,
  };
}
