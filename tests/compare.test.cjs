const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8').split('<script>')[1].split('</script>')[0];
const ctx={TextEncoder,TextDecoder,Uint8Array,Uint32Array,DataView,Blob,File,DecompressionStream,crypto:crypto.webcrypto,URL,console};vm.createContext(ctx);vm.runInContext(script.slice(0,script.indexOf('// Bind browser controls')),ctx);
const run=s=>vm.runInContext(s,ctx);
(async()=>{
 await run(`async function makeFixture(obj,include=false){let f=Object.entries(obj).map(([p,t])=>entry(p,enc.encode(t)));return (await pack(f,scan(f,'fixture'),include)).zip}`);
 ctx.old=await run(`makeFixture({'index.html':'old','unchanged.txt':'same','assets/lost.png':'lost','assets/old.png':'move','package.json':'{"dependencies":{"react":"18","old":"1"}}','package-lock.json':'old','.env':'secret'},true)`);
 ctx.next=await run(`makeFixture({'index.html':'new','unchanged.txt':'same','assets/new.png':'move','package.json':'{"dependencies":{"react":"19","new":"1"}}','package-lock.json':'new','.env':'secret','added.txt':'hello'})`);
 const r=await run(`(async()=>compareSnapshots(await snapshotForCompare(new File([old],'old.lifeboat')),await snapshotForCompare(new File([next],'new.lifeboat'))))()`);
 assert.equal(r.counts.unchanged,1);assert.equal(r.counts.modified,3);assert.equal(r.counts.absent,2);assert.equal(r.counts.added,2);assert.equal(r.counts['omission-reported'],1);
 assert.equal(r.renameCandidates.length,1);assert.equal(r.renameCandidates[0].from,'assets/old.png');assert.equal(r.renameCandidates[0].to,'assets/new.png');assert(r.risks.some(x=>x.path==='assets/lost.png'&&x.kind==='asset-absent'));assert(r.risks.some(x=>x.path==='package-lock.json'&&x.kind==='lockfile-modified'));
 assert.equal(r.dependencyChanges.length,3);assert(r.dependencyChanges.some(x=>x.key==='dependencies:react'&&x.status==='specification-changed'));assert.equal(r.execution,'not-run');assert(!JSON.stringify(r).includes('"secret"'));
 const same=await run(`(async()=>{let s=await snapshotForCompare(new File([old],'old.lifeboat'));return compareSnapshots(s,s)})()`);assert.equal(same.changes.length,0);
 const bad=await run(`(async()=>{let f=await readZip(new File([next],'x'),true);f.find(x=>x.path==='project/index.html').bytes[0]^=1;return writeZip(f)})()`);ctx.bad=bad;await assert.rejects(run(`snapshotForCompare(new File([bad],'bad'))`),/SHA-256/);
 const ambiguous=await run(`(async()=>{let a=await makeFixture({'a.txt':'same','b.txt':'same'}),b=await makeFixture({'c.txt':'same'});return compareSnapshots(await snapshotForCompare(new File([a],'a')),await snapshotForCompare(new File([b],'b')))})()`);assert.equal(ambiguous.renameCandidates.length,0);
 console.log('PASS comparison: archive verification, additions, omissions, modifications, assets, locks, dependency changes, unique/ambiguous move candidates, unchanged and tamper rejection');
})().catch(e=>{console.error(e);process.exit(1)});
