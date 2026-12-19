const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict'), crypto=require('node:crypto');
let html=fs.readFileSync(require('node:path').join(__dirname,'../index.html'),'utf8'), script=html.split('<script>')[1].split('</script>')[0];
const sandbox={TextEncoder,TextDecoder,Uint8Array,Uint32Array,DataView,Blob,File,DecompressionStream,crypto:crypto.webcrypto,URL,console};vm.createContext(sandbox);vm.runInContext(script.slice(0,script.indexOf('for(let id of')),sandbox);
const run=code=>vm.runInContext(code,sandbox);
(async()=>{
const fixtures=[['index.html','<img src="missing.png">'],['assets/a.bin',Uint8Array.from([0,255,128,25])],['README.md','# fixture'],['package.json','{"dependencies":{"react":"^19"}}'],['.env','TOKEN=private'],['node_modules/a.js','ignore'],['private.pem','key'],['config.json','{"api_key":"sk-abcdefghijklmnopqrstuvxyz"}']];sandbox.fixtures=fixtures;
const result=await run(`(async()=>{let f=fixtures.map(([p,d])=>entry(p,typeof d==='string'?enc.encode(d):d));let r=scan(f,'fixture');let p=await pack(f,r,false);let v=await verifyBundle(await readZip(new File([p.zip],'fixture.lifeboat'),true));return {p,v,r}})()`);
assert.equal(result.p.manifest.files.length,4);assert.equal(result.p.manifest.omitted.length,4);assert(result.r.issues.some(x=>x.kind==='疑似缺失资源'));assert.deepEqual(Array.from(result.v.files.find(f=>f.path==='assets/a.bin').bytes),[0,255,128,25]);
for(const f of result.v.files){let row=result.p.manifest.files.find(x=>x.path===f.path);assert.equal(row.sha256,crypto.createHash('sha256').update(f.bytes).digest('hex'))}
// Folder uploads expose a relative path even when the selection contains one file.
for (const name of ['photo.ZIP', 'backup.lifeboat']) {
  const path = '备份/old/' + name;
  const original = new File([result.p.zip], name);
  Object.defineProperty(original, 'webkitRelativePath', {value: path});
  sandbox.selection = [original];
  const folder = await run('readSelection(selection)');
  assert.equal(folder.name, '备份');
  assert.equal(folder.bundle, false);
  assert.equal(folder.files.length, 1);
  assert.equal(folder.files[0].path, path);
  assert.deepEqual(folder.files[0].bytes, new Uint8Array(await original.arrayBuffer()));

  sandbox.selection = [new File([result.p.zip], name)];
  const direct = await run('readSelection(selection)');
  assert.equal(direct.name, name);
  assert.equal(direct.bundle, name.endsWith('.lifeboat'));
  assert.ok(direct.files.some(f => f.path === 'lifeboat.json'));

  sandbox.selection.push(new File(['notes'], 'notes.txt'));
  const multi = await run('readSelection(selection)');
  assert.equal(multi.bundle, false);
  assert.deepEqual(Array.from(multi.files, f => f.path), [name, 'notes.txt']);
}
sandbox.bundle=result.p.zip;await assert.rejects(run(`(async()=>{let f=await readZip(new File([bundle],'x.lifeboat'),true);f.find(x=>x.path==='project/assets/a.bin').bytes[0]^=1;return verifyBundle(f)})()`),/SHA-256/);
await assert.rejects(run(`(async()=>readZip(new File([writeZip([{path:'../escape',bytes:enc.encode('x')}])],'x.zip')))()`),/不安全/);
if(process.argv[2]){sandbox.qci=new File([fs.readFileSync(process.argv[2])],'project.zip');let q=await run(`(async()=>{let f=await readZip(qci);let p=await pack(f,scan(f,'QCILens'),false);let v=await verifyBundle(await readZip(new File([p.zip],'qci.lifeboat'),true));return {original:f.length,kept:v.files.length,omitted:p.manifest.omitted.length,zip:p.zip}})()`);console.log('External ZIP',q.original,q.kept,q.omitted);}console.log('PASS: source audit, exclusion, SHA-256, binary preservation, tamper rejection, traversal rejection, real deflate ZIP round trip');
})().catch(e=>{console.error(e);process.exit(1)});
