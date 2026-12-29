// Called only on a directly opened and verified strict bundle. No project code,
// no path extraction and no replacement of the uncompressed manifest bytes.
function compressionAvailable() {
  try {
    new CompressionStream("deflate-raw");
    new DecompressionStream("deflate-raw");
    return true;
  } catch {
    return false;
  }
}

async function verifyCompactCopy(blob, originals) {
  const entries = await zipDirectory(blob, true, MAXTOTAL);
  if (entries.length !== originals.length) throw Error("副本条目数不符。");
  // Compare verbatim, one member at a time, including unknown manifest fields.
  for (let i = 0; i < entries.length; i++) {
    const row = entries[i],
      original = originals[i];
    if (row.path !== original.path || row.size !== original.bytes.length)
      throw Error("副本路径或长度不符。");
    const content = await readMember(row);
    for (let j = 0; j < content.length; j++)
      if (content[j] !== original.bytes[j]) throw Error("副本内容不符。");
  }
}

async function compactCopy(original, files, progress) {
  if (!compressionAvailable())
    throw Error("此浏览器不支持压缩副本。可使用电脑版 Lifeboat 命令行。");
  const rows = [
    { path: "lifeboat.json", bytes: original.meta },
    ...files.map((f) => ({ path: "project/" + f.path, bytes: f.bytes })),
  ];
  const compressed = new Map();
  let size = 22;
  for (const { path, bytes } of rows) {
    if (bytes.length) {
      const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate-raw"));
      const payload = new Uint8Array(await new Response(stream).arrayBuffer());
      if (payload.length < bytes.length) compressed.set(path, payload);
    }
    size += 76 + 2 * enc.encode(path).length + (compressed.get(path) ?? bytes).length;
  }
  if (size >= original.size) return null;
  progress?.("正在逐项复核压缩后的文件和原始清单…");
  const result = writeZip(rows, compressed);
  compressed.clear();
  if (result.size !== size || result.size > MAXBUNDLE) throw Error("压缩副本长度异常。");
  await verifyCompactCopy(result, rows);
  return result;
}
