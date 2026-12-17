const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8').split('<script>')[1].split('</script>')[0];
const ctx={TextEncoder,TextDecoder,Uint8Array,Uint32Array,DataView,Blob,File,DecompressionStream,crypto:crypto.webcrypto,URL,console};vm.createContext(ctx);vm.runInContext(script.slice(0,script.indexOf('for(let id of')),ctx);
const run=s=>vm.runInContext(s,ctx);
(async()=>{
 const out=await run(`(async()=>{let files=[entry('index.html',enc.encode('<h1>Demo</h1>')),entry('.env',enc.encode('KEY=example'))];return makeTransfer(files,scan(files,'demo'),{goal:'继续开发😀',pending:'Test offline'})})()`);
 ctx.transfer=out.zip; const entries=await run(`readZip(new File([transfer],'transfer.zip'),true)`);
 assert.equal(entries.length,3);let byName=Object.fromEntries(entries.map(e=>[e.path,e.bytes]));let rec=JSON.parse(Buffer.from(byName['handoff.json']).toString());
 assert.equal(rec.context.goal,'继续开发😀'); assert.equal(rec.bundle.sha256,crypto.createHash('sha256').update(byName['project.lifeboat']).digest('hex'));assert.equal(rec.bundle.bytes,byName['project.lifeboat'].length);assert.equal(rec.verification.execution,'not-run');
 ctx.inner=byName['project.lifeboat'];const verified=await run(`(async()=>verifyBundle(await readZip(new File([inner],'project.lifeboat'),true)))()`);assert.equal(verified.files.length,1);assert.equal(verified.manifest.omitted.length,1);
 assert.throws(()=>run(`normalizeContext({goal:'a'.repeat(4001)})`),/无效/); assert.throws(()=>run(`normalizeContext({goal:'sk-abcdefghijklmnopqrstuvxyz'})`),/密钥/); assert.throws(()=>run(`normalizeContext({goal:123})`),/无效/);
 if(process.argv[2]){fs.mkdirSync(process.argv[2],{recursive:true});for(const [n,b] of Object.entries(byName))fs.writeFileSync(path.join(process.argv[2],n),b)}
 console.log('PASS handoff: exact archive binding, note round-trip, secret omission, status boundaries, validation');
})().catch(e=>{console.error(e);process.exit(1)});
