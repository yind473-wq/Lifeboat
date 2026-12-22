// One independent wire fixture crosses from the offline page to the stdlib CLI.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const { execFileSync } = require("node:child_process");
const root = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const script = html.split("<script>")[1].split("// Bind browser controls")[0];
const context = {
  TextEncoder,
  TextDecoder,
  Uint8Array,
  Uint32Array,
  DataView,
  Blob,
  File,
  DecompressionStream,
  crypto: require("node:crypto").webcrypto,
  URL,
  console,
};
vm.createContext(context);
const run = (code) => vm.runInContext(code, context);
run(script);
const cli = (...args) =>
  JSON.parse(
    execFileSync(process.env.PYTHON || "python", ["-m", "tools", ...args], {
      cwd: root,
      encoding: "utf8",
    }),
  );
const plain = (object) => JSON.parse(JSON.stringify(object));
async function test(dir) {
  // A runtime without CompressionStream must keep ordinary ZIP export usable.
  assert.equal(run("compressionAvailable()"), false);
  await assert.rejects(run("compactCopy({}, [])"), /浏览器不支持/);
  const fixture =
    'const one = [{path:"item",bytes:new Uint8Array([1])}];const checkedCopy=writeZip(one);';
  run(fixture);
  await run("verifyCompactCopy(checkedCopy, one)");
  await assert.rejects(
    run('verifyCompactCopy(checkedCopy, [{path:"item",bytes:new Uint8Array([2])}])'),
    /副本内容不符/,
  );
  const filtered = await run(
    "(async()=>{const marker=enc.encode('api_key='+'m'.repeat(20));const raw=new Uint8Array(262180);raw.set(marker,262140);const files=[entry('normal.rs',enc.encode('main')),entry('fake.bin',new Uint8Array([80,75,3,4])),entry('opaque.data',raw),entry('private.lifeboat',enc.encode('hidden'))];const report=scan(files,'test'); const output=await makeTransfer(files,report,{});const part=(await readZip(output.zip)).find(f=>f.path==='project.lifeboat');return (await verifyBundle(await readZip(new Blob([part.bytes]),true))).manifest;})()",
  );
  assert.deepEqual(plain(filtered.files.map((f) => f.path)), ["normal.rs"]);
  assert.equal(filtered.omitted.filter((f) => f.reason === "nested-archive").length, 2);
  assert.equal(filtered.omitted.length, 3);
  const example = await run("recoveryExample()");
  assert.equal(
    example.target.summary.inventory_id,
    "56994ad6c4ff2dece0ab162d641951f4454a08ccaf8d1fb04ff481e4adbd2c1a",
  );
  context.exercise = example;
  const partial = await run("planRecovery(exercise.target,exercise.archives.slice(0,1))");
  assert.equal(partial.status, "incomplete");
  assert.equal(partial.counts.different, 1);
  assert.equal(partial.counts.missing, 1);
  const before = await run("planRecovery(exercise.target,exercise.archives)");
  assert.equal(before.status, "ready");
  assert.equal(before.counts.remapped, 1);
  context.preview = before;
  await assert.rejects(run("rebuildRecovery(exercise.target,exercise.archives,'',preview)"));
  await assert.rejects(
    run("rebuildRecovery(exercise.target,exercise.archives.slice(1),exercise.expected,preview)"),
  );
  await assert.rejects(run("planRecovery(exercise.target,Array(9).fill(exercise.archives[0]))"));
  await assert.rejects(run("planRecovery(exercise.target,exercise.archives,'x')"));
  const broken = new File([new Uint8Array([3, 2, 1])], "bad.lifeboat");
  context.broken = broken;
  await assert.rejects(run("planRecovery(exercise.target,[...exercise.archives,broken])"));
  for (const data of [
    { ...example.target.data, more: "fields" },
    { ...example.target.data, files: [] },
    { ...example.target.data, omitted: [{ path: "README.md", reason: "hidden", bytes: 12 }] },
    { ...example.target.data, sensitiveFilesIncluded: 1 },
    { ...example.target.data, omitted: [{ path: "x", reason: "bad code", bytes: 1 }] },
    { ...example.target.data, files: [{ path: "bad", bytes: true, sha256: "a".repeat(64) }] },
  ]) {
    context.bad = data;
    await assert.rejects(run("reference(bad)"));
  }
  const inputs = [
    [
      ["\u{1F30A}/文件", "one"],
      ["\uE000", "two"],
      ["a", "three"],
      ["empty", ""],
      ["\u2028name", "two"],
    ],
    [
      ["旧名", "one"],
      ["a", "three"],
      ["empty", ""],
      [".env", "keep-out"],
    ],
    [
      ["\uE000", "two"],
      ["old", "other"],
    ],
  ];
  const paths = [];
  for (const [i, rows] of inputs.entries()) {
    context.rows = rows;
    const file = await run(
      "(async()=>{const files=rows.map(([p,v])=>entry(p,enc.encode(v)));return (await pack(files,scan(files,'mixed'),false)).zip})()",
    );
    paths.push(path.join(dir, i + ".lifeboat"));
    fs.writeFileSync(paths[i], new Uint8Array(await file.arrayBuffer()));
  }
  const inventory = path.join(dir, "ref.json");
  const pin = cli("inventory", paths[0], "--output", inventory).inventory_id;
  context.ref = new File([fs.readFileSync(inventory)], "ref.json");
  context.donors = paths
    .slice(1)
    .reverse()
    .map((f) => new File([fs.readFileSync(f)], path.basename(f)));
  context.expected = pin;
  const output = path.join(dir, "python.lifeboat");
  const summary = cli(
    "rescue",
    inventory,
    ...paths.slice(1),
    "--details",
    "--expect",
    pin,
    "--output",
    output,
  );
  const result = await run(
    "(async()=>{const target=await readReference(ref);return rebuildRecovery(target,donors,expected,await planRecovery(target,donors))})()",
  );
  assert.deepEqual(plain(result.report), summary);
  const browser = path.join(dir, "browser.lifeboat");
  fs.writeFileSync(browser, new Uint8Array(await result.zip.arrayBuffer()));
  assert.equal(cli("inventory", browser).inventory_id, pin);
  assert.equal(summary.counts.remapped, 2);
  assert.equal(summary.execution, "not-run");
  const reservePath = path.join(dir, "reserve.lifeboat");
  const predicted = cli(
    "reserve",
    inventory,
    ...paths.slice(1),
    "--expect",
    pin,
    "--output",
    reservePath,
  );
  const saved = await run(
    "(async()=>{const target=await readReference(ref);let inputs; const plan=await planRecovery(target,donors,expected,{onSources:values=>{inputs=values}}); const spec=await prepareReserve(target,donors,inputs,plan);return buildReserve(target,donors,expected,plan,spec)})()",
  );
  assert.equal(saved.trials, predicted.loss_plans_verified);
  assert.equal(saved.zip.size, predicted.archive_bytes);
  context.protection = saved.zip;
  const checked = await run("inspectDonor(protection,MAXTOTAL)");
  assert.equal(checked.summary.inventory_id, predicted.reserve_inventory_id);
  assert.equal(checked.summary.sensitive_files_included, true);
  const safeguarded = await run(
    "(async()=>planRecovery(await readReference(ref),[...donors,protection]))()",
  );
  assert.equal(safeguarded.survives_any_one_source_loss, true);
  const filtering = await run(
    "(async()=>{const items=(await verifyBundle(await readZip(protection,true))).files;return planPack(items,scan(items,'private'),false).keep.length})()",
  );
  assert.equal(filtering, 0);
  const reassembled = await run(
    "(async()=>planRecovery(await readReference(ref),[donors[0],protection]))()",
  );
  assert.equal(reassembled.status, "ready");
}
const workspace = fs.mkdtempSync(path.join(os.tmpdir(), "lifeboat-wire-"));
test(workspace)
  .then(() =>
    console.log("PASS JS/CLI plan, Unicode, renamed bytes, stale sources, pin and readback"),
  )
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(() => fs.rmSync(workspace, { recursive: true, force: true }));
