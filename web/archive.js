"use strict";
const $ = (id) => document.getElementById(id),
  MAXZIP = 80 * 1024 * 1024,
  MAXTOTAL = 150 * 1024 * 1024,
  MAXFILE = 2 * 1024 * 1024,
  MAXCOUNT = 5000,
  dec = new TextDecoder();
let current = null,
  busy = false,
  sourceFiles = [];
const excluded = /(^|\/)(node_modules|\.git|\.next|\.venv|__pycache__|dist|build|Pods)(\/|$)/;
const textExt =
  /\.(html?|css|scss|[cm]?[jt]sx?|json|md|ya?ml|toml|py|swift|xml|svg|env|txt|lock)$/i;
const norm = (s) => {
  let out = [];
  for (let p of s.replace(/\\/g, "/").split("/")) {
    if (!p || p === ".") continue;
    if (p === "..") {
      if (!out.length) return null;
      out.pop();
    } else out.push(p);
  }
  return out.join("/");
};
function safePath(p) {
  if (
    typeof p !== "string" ||
    !p ||
    /[:\\\x00-\x1f]/.test(p) ||
    p.split("/").length > 128 ||
    p.split("/").some((x) => !x || x === "." || x === "..") ||
    enc.encode(p).length > 4096 ||
    dec.decode(enc.encode(p)) !== p
  )
    throw Error("不安全的归档路径");
  return p;
}
function checkPaths(paths) {
  const tree = new Map();
  for (const path of paths) {
    const parts = safePath(path).split("/");
    let directory = tree;
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      const key = part.normalize("NFC").toUpperCase().toLowerCase();
      const last = i === parts.length - 1;
      const found = directory.get(key);
      if (found) {
        if (found.part !== part) throw Error("路径大小写或 Unicode 冲突");
        if (!found.children || last) throw Error("重复路径或文件目录冲突");
        directory = found.children;
      } else {
        const children = last ? null : new Map();
        directory.set(key, { part, children });
        directory = children;
      }
    }
  }
}
function strictManifest(bytes) {
  let raw = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes),
    value = JSON.parse(raw),
    stack = [],
    re = /"(?:[^"\\]|\\[\s\S])*"|[{}\[\]]/g,
    m;
  while ((m = re.exec(raw))) {
    if (stack.length > 128) throw Error("清单嵌套过深");
    let token = m[0];
    if (token === "{" || token === "[") stack.push(token === "{" ? new Set() : null);
    else if (token === "}" || token === "]") stack.pop();
    else {
      let i = re.lastIndex;
      while (i < raw.length && /\s/.test(raw[i])) i++;
      if (raw[i] === ":" && stack.at(-1)) {
        let key = JSON.parse(token),
          set = stack.at(-1);
        if (set.has(key)) throw Error("清单含重复 JSON 键");
        set.add(key);
      }
    }
  }
  return value;
}
const MAXBUNDLE = 160 * 1024 * 1024,
  META_LIMIT = 8 * 1024 * 1024,
  enc = new TextEncoder();
const crcTable = Uint32Array.from({ length: 256 }, (_, i) => {
  for (let j = 0; j < 8; j++) i = i & 1 ? 0xedb88320 ^ (i >>> 1) : i >>> 1;
  return i >>> 0;
});
function crc32(bytes) {
  let c = 0xffffffff;
  for (let n of bytes) c = crcTable[(c ^ n) & 255] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
function entry(path, bytes) {
  let wanted = !excluded.test(path) && (textExt.test(path) || /(^|\/)\.env[^/]*$/.test(path));
  return {
    path,
    size: bytes.length,
    bytes,
    text: wanted && bytes.length <= MAXFILE ? dec.decode(bytes) : null,
    note: wanted && bytes.length > MAXFILE ? "文本超过 2 MB，未读取" : null,
  };
}
// A renamed bundle may need the extra manifest slot or metadata allowance.
class ZipLimitError extends Error {}

// Validate the entire directory before decoding any members. A recovery
// may skip unreadable payloads, never unsafe names or invalid envelopes.
async function zipDirectory(file, bundle, maxPayload, allowDirectories = false) {
  if (file.size > (bundle ? MAXBUNDLE : MAXZIP)) throw Error("归档文件超过容量限制");
  return parseZipDirectory(await file.arrayBuffer(), bundle, maxPayload, allowDirectories);
}
function parseZipDirectory(b, bundle, maxPayload, allowDirectories = false) {
  let v = new DataView(b),
    u = new Uint8Array(b),
    r16 = (p) => v.getUint16(p, true),
    r32 = (p) => v.getUint32(p, true),
    e = -1;
  for (let p = b.byteLength - 22; p >= Math.max(0, b.byteLength - 65557); p--) {
    if (r32(p) === 0x06054b50 && p + 22 + r16(p + 20) === b.byteLength) {
      e = p;
      break;
    }
  }
  if (e < 0) throw Error("无有效 ZIP 中央目录");
  if (e >= 20 && r32(e - 20) === 0x07064b50) throw Error("不支持 ZIP64");
  if (r16(e + 4) || r16(e + 6) || r16(e + 8) !== r16(e + 10)) throw Error("不支持分卷 ZIP");
  let count = r16(e + 10),
    startDir = r32(e + 16),
    p = startDir,
    total = 0,
    files = [],
    seen = new Set(),
    limit = bundle ? maxPayload + META_LIMIT : MAXTOTAL;
  if (count > MAXCOUNT + (bundle ? 1 : 0)) throw new ZipLimitError("ZIP 文件过多");
  if (r32(e + 12) > META_LIMIT || startDir + r32(e + 12) !== e)
    throw Error("ZIP 目录长度不符");
  function checkExtra(start, length) {
    const end = start + length;
    while (start < end) {
      if (start + 4 > end || r16(start) === 1) throw Error("无效的 ZIP 扩展字段或 ZIP64");
      start += 4 + r16(start + 2);
      if (start > end) throw Error("ZIP 扩展字段长度不符");
    }
  }
  const intervals = [];
  const filenameDecoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
  for (let i = 0; i < count; i++) {
    if (p + 46 > e || r32(p) !== 0x02014b50) throw Error("ZIP 目录损坏");
    let flags = r16(p + 8),
      method = r16(p + 10),
      checksum = r32(p + 16),
      comp = r32(p + 20),
      size = r32(p + 24),
      nl = r16(p + 28),
      el = r16(p + 30),
      cl = r16(p + 32),
      off = r32(p + 42),
      mode = (r32(p + 38) >>> 16) & 0xf000;
    if (r16(p + 34) || [comp, size, off].includes(0xffffffff))
      throw Error("不支持分卷或 ZIP64 条目");
    if (p + 46 + nl + el + cl > e) throw Error("目录超出范围");
    checkExtra(p + 46 + nl, el);
    let raw = filenameDecoder.decode(u.subarray(p + 46, p + 46 + nl));
    p += 46 + nl + el + cl;
    let directory = raw.endsWith("/"),
      path = safePath(directory ? raw.slice(0, -1) : raw);
    if (bundle && !(flags & 0x800) && /[^\x00-\x7f]/.test(raw))
      throw Error("救生包文件名缺少 UTF-8 标记");
    if (seen.has(path)) throw Error("重复或无效文件路径");
    seen.add(path);
    if (mode && mode !== (directory ? 0x4000 : 0x8000)) throw Error("不支持非普通文件");
    if (flags & 1) throw Error("不支持加密 ZIP");
    if (flags & ~0x80e) throw Error("不支持的 ZIP 标志");
    if (method !== 0 && method !== 8) throw Error("不支持的 ZIP 压缩方式 " + method);
    if (method === 0 && comp !== size) throw Error("文件长度不符");
    if (directory && (size || (bundle && !allowDirectories))) throw Error("无效的目录条目");
    if (bundle && !allowDirectories && path === "lifeboat.json" && size > META_LIMIT)
      throw Error("清单过大");
    total += size;
    if (total > limit) throw new ZipLimitError("归档解压体积超限");
    if (
      off + 30 > startDir ||
      r32(off) !== 0x04034b50 ||
      r16(off + 8) !== method ||
      r16(off + 6) !== flags
    )
      throw Error("文件头损坏");
    if (r32(off + 18) === 0xffffffff || r32(off + 22) === 0xffffffff) throw Error("不支持 ZIP64");
    if (
      !(flags & 8) &&
      (r32(off + 14) !== checksum || r32(off + 18) !== comp || r32(off + 22) !== size)
    )
      throw Error("ZIP 文件头的 CRC 或长度与中央目录不一致");
    let localName = off + 30,
      body = localName + r16(off + 26) + r16(off + 28);
    if (
      body + comp > startDir ||
      filenameDecoder.decode(u.subarray(localName, localName + r16(off + 26))) !== raw
    )
      throw Error("压缩内容越界或名称不符");
    checkExtra(localName + r16(off + 26), r16(off + 28));
    let end = body + comp;
    if (flags & 8) {
      const matches = (start) =>
        start + 12 <= startDir &&
        r32(start) === checksum &&
        r32(start + 4) === comp &&
        r32(start + 8) === size;
      if (matches(end)) end += 12;
      else if (end + 16 <= startDir && r32(end) === 0x08074b50 && matches(end + 4)) end += 16;
      else throw Error("ZIP 数据描述符无效");
    }
    intervals.push([off, end]);
    if (!directory)
      files.push({ path, size, method, checksum, data: u.subarray(body, body + comp) });
  }
  intervals.sort((a, b) => a[0] - b[0]);
  if (intervals.some(([start], i) => i > 0 && start < intervals[i - 1][1]))
    throw Error("ZIP 文件范围重叠");
  if (p !== e) throw Error("ZIP 中央目录长度不符");
  checkPaths(files.map((f) => f.path));
  return files;
}
// Return null for an individual corrupt payload only in explicit salvage mode.
async function readMember({ path, size, method, checksum, data }, salvage = false) {
  let bytes = data;
  if (method === 8) {
    let reader;
    try {
      reader = new Blob([data])
        .stream()
        .pipeThrough(new DecompressionStream("deflate-raw"))
        .getReader();
    } catch {
      throw Error("浏览器不支持 raw deflate，请尝试新版 Safari 或 Chrome");
    }
    bytes = new Uint8Array(size);
    let n = 0;
    try {
      while (true) {
        const z = await reader.read();
        if (z.done) break;
        if (n + z.value.length > size) {
          await reader.cancel();
          throw Error("解压长度超限");
        }
        bytes.set(z.value, n);
        n += z.value.length;
      }
      if (n !== size) throw Error("解压长度不符");
    } catch (error) {
      if (salvage) return null;
      throw error;
    } finally {
      reader.releaseLock();
    }
  }
  if (crc32(bytes) !== checksum) {
    if (salvage) return null;
    throw Error("CRC 校验失败：" + path);
  }
  return bytes;
}

async function readZip(file, bundle = false, { binary = false, maxPayload = MAXTOTAL } = {}) {
  const members = await zipDirectory(file, bundle, maxPayload);
  return readMembers(members, binary);
}
async function readMembers(members, binary = false) {
  const files = [];
  for (const member of members) {
    const { path, size } = member;
    const bytes = await readMember(member);
    files.push(binary ? { path, bytes, size } : entry(path, bytes));
  }
  return files;
}

async function readFiles(list) {
  let total = 0,
    files = [],
    seen = new Set();
  if (list.length > MAXCOUNT) throw Error("文件过多");
  for (let f of list) {
    total += f.size;
    if (total > MAXTOTAL) throw Error("文件总量超过 150 MiB");
    let path = safePath(f.webkitRelativePath || f.name);
    if (!path || seen.has(path)) throw Error("存在重复或无效文件名");
    seen.add(path);
    files.push(entry(path, new Uint8Array(await f.arrayBuffer())));
  }
  checkPaths(files.map((f) => f.path));
  return files;
}
function writeZip(files, deflated = null) {
  let chunks = [],
    central = [],
    offset = 0;
  for (let f of files) {
    let name = enc.encode(f.path),
      compressed = deflated?.get(f.path),
      method = compressed ? 8 : 0,
      data = compressed ?? f.bytes;
    if (name.length > 65535) throw Error("文件路径过长");
    let crc = crc32(f.bytes),
      h = new Uint8Array(30 + name.length),
      v = new DataView(h.buffer);
    v.setUint32(0, 0x04034b50, true);
    v.setUint16(4, 20, true);
    v.setUint16(6, 0x800, true);
    v.setUint16(8, method, true);
    v.setUint16(12, 33, true);
    v.setUint32(14, crc, true);
    v.setUint32(18, data.length, true);
    v.setUint32(22, f.bytes.length, true);
    v.setUint16(26, name.length, true);
    h.set(name, 30);
    let c = new Uint8Array(46 + name.length),
      w = new DataView(c.buffer);
    w.setUint32(0, 0x02014b50, true);
    w.setUint16(4, 20, true);
    w.setUint16(6, 20, true);
    w.setUint16(8, 0x800, true);
    w.setUint16(10, method, true);
    w.setUint16(14, 33, true);
    w.setUint32(16, crc, true);
    w.setUint32(20, data.length, true);
    w.setUint32(24, f.bytes.length, true);
    w.setUint16(28, name.length, true);
    w.setUint32(42, offset, true);
    c.set(name, 46);
    chunks.push(h, data);
    central.push(c);
    offset += h.length + data.length;
  }
  let e = new Uint8Array(22),
    v = new DataView(e.buffer),
    cs = central.reduce((n, c) => n + c.length, 0);
  v.setUint32(0, 0x06054b50, true);
  v.setUint16(8, files.length, true);
  v.setUint16(10, files.length, true);
  v.setUint32(12, cs, true);
  v.setUint32(16, offset, true);
  return new Blob([...chunks, ...central, e], { type: "application/zip" });
}
async function sha256(bytes) {
  if (!globalThis.crypto?.subtle) throw Error("SHA-256 需要 HTTPS 或支持本地文件的浏览器");
  return [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))]
    .map((n) => n.toString(16).padStart(2, "0"))
    .join("");
}
