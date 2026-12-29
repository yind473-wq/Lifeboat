const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const script=fs.readFileSync(require('node:path').join(__dirname,'../index.html'),'utf8').split('<script>')[1].split('</script>')[0];
const ctx={TextEncoder,TextDecoder,Uint8Array,Uint32Array,DataView,Blob,File,DecompressionStream,crypto:crypto.webcrypto,URL,console};
vm.createContext(ctx);vm.runInContext(script.slice(0,script.indexOf('// Bind browser controls')),ctx);
const run=s=>vm.runInContext(s,ctx);
(async()=>{
for(const p of ['a/../b','/a','a//b','a/./b','a:b','a\\b','a'.repeat(4097)]){
 ctx.p=p;assert.throws(()=>run('safePath(p)'),/不安全/);
}
for(const paths of [['A.txt','a.txt'],['foo/a','Foo/b'],['foo','foo/bar'],['foo/bar','foo'],['a','a']]){
 ctx.paths=paths;assert.throws(()=>run('checkPaths(paths)'),/冲突|重复/);
}
ctx.paths=['中文/文件.txt','中文/其他.txt','empty.txt'];run('checkPaths(paths)');
for(const raw of ['{"schema":"a","schema":"b"}','{"nested":{"a":1,"\\u0061":2}}']){
 ctx.raw=raw;assert.throws(()=>run('strictManifest(enc.encode(raw))'),/重复/);
}
ctx.raw='{"a":[{"x":1},{"x":2}],"s":"a: { test }"}';assert.equal(run('strictManifest(enc.encode(raw)).a.length'),2);
// Legacy manifest-only archives remain inspectable even though new exports require a file.
ctx.emptyManifest = JSON.stringify({schema:'lifeboat.bundle.v1', files:[], omitted:[]});
const empty = await run('verifyBundle([entry("lifeboat.json", enc.encode(emptyManifest))])');
assert.equal(empty.files.length, 0);
const result=await run('(async()=>{let f=[entry("中文/文件.txt",enc.encode("hello"))];let p=await pack(f,scan(f,"legacy"),false);let rows=await readZip(new File([p.zip],"x.lifeboat"),true);let meta=rows.find(f=>f.path==="lifeboat.json");let m=JSON.parse(dec.decode(meta.bytes));delete m.name;rows[rows.indexOf(meta)]=entry("lifeboat.json",enc.encode(JSON.stringify(m)));return verifyBundle(rows)})()');
assert.equal(result.manifest.name,'Recovered project');assert.equal(result.files[0].path,'中文/文件.txt');
console.log('PASS portable paths, collisions, duplicate manifest keys, Unicode and legacy name');
})().catch(e=>{console.error(e);process.exit(1)});
