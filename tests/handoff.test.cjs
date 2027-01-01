const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8').split('<script>')[1].split('</script>')[0];
const ctx={TextEncoder,TextDecoder,Uint8Array,Uint32Array,DataView,Blob,File,DecompressionStream,crypto:crypto.webcrypto,URL,console};vm.createContext(ctx);vm.runInContext(script.slice(0,script.indexOf('// Bind browser controls')),ctx);
const run=s=>vm.runInContext(s,ctx);
(async()=>{
 const out=await run(`(async()=>{let files=[entry('index.html',enc.encode('<h1>Demo</h1>')),entry('.env',enc.encode('KEY=example'))];return makeTransfer(files,scan(files,'demo'),{goal:'继续开发😀',pending:'Test offline'})})()`);
 ctx.transfer=out.zip; const entries=await run(`readZip(new File([transfer],'transfer.zip'),true)`);
 assert.equal(entries.length,3);let byName=Object.fromEntries(entries.map(e=>[e.path,e.bytes]));let rec=JSON.parse(Buffer.from(byName['handoff.json']).toString());
 assert.equal(rec.context.goal,'继续开发😀'); assert.equal(rec.bundle.sha256,crypto.createHash('sha256').update(byName['project.lifeboat']).digest('hex'));assert.equal(rec.bundle.bytes,byName['project.lifeboat'].length);assert.equal(rec.verification.execution,'not-run');
 ctx.inner=byName['project.lifeboat'];const verified=await run(`(async()=>verifyBundle(await readZip(new File([inner],'project.lifeboat'),true)))()`);assert.equal(verified.files.length,1);assert.equal(verified.manifest.omitted.length,1);
 assert.throws(()=>run(`normalizeContext({goal:'a'.repeat(4001)})`),/无效/); assert.throws(()=>run(`normalizeContext({goal:'sk-'+'x'.repeat(25)})`),/密钥/); assert.throws(()=>run(`normalizeContext({goal:123})`),/无效/);
 // Import by the v1 wrapper contents, independent of the archive name.
 const readOuter = rows => {
   ctx.rows = rows;
   return run("readProject([new File([writeZip(rows)], 'renamed.ZIP')])");
 };
 const opened = await readOuter(entries);
 assert.equal(opened.transfer, true);
 assert.equal(opened.name, 'demo');
 assert.deepEqual(Array.from(opened.files, f => f.path), ['index.html']);
 assert.equal(opened.files[0].text, '<h1>Demo</h1>');
 assert.equal(opened.manifest.omitted.length, 1);

 // Follow the offline checker's advice on the original export, without re-packing it.
 // Both a renamed ZIP copy and the extracted bundle must recover only project bytes.
 const sample = await run(`(async () => {
   const files = [
     entry('目录/hello.txt', enc.encode('你好 🌊')),
     entry('assets/image.bin', Uint8Array.of(0, 255, 128, 65)),
     entry('empty.txt', new Uint8Array()),
     entry('.env', enc.encode('KEY=example')),
   ];
   return makeTransfer(files, scan(files, 'recovery'), {goal:'private note'});
 })()`);
 ctx.originalZip = sample.zip;
 ctx.extractedBundle = await run(
   "readZip(originalZip).then(rows => rows.find(f => f.path === 'project.lifeboat').bytes)"
 );
 for (const name of ['backup.zip', 'backup.bin.zip', 'backup.lifeboat.zip', 'project.lifeboat']) {
   const outer = name.endsWith('.zip');
   ctx.recoveryInput = new File([outer ? sample.zip : ctx.extractedBundle], name);
   const project = await run('readProject([recoveryInput])');
   assert.equal(project.transfer, outer);
   assert.equal(project.manifest.omitted.length, 1);
   ctx.recovered = project.files;
   const restored = await run('readZip(writeZip(recovered))');
   assert.deepEqual(Object.fromEntries(Array.from(restored, f => [f.path, Array.from(f.bytes)])), {
     '目录/hello.txt': Array.from(new TextEncoder().encode('你好 🌊')),
     'assets/image.bin': [0, 255, 128, 65],
     'empty.txt': [],
   });
 }

 // The same suffix may name the outer transfer or the bare bundle inside it.
 const innerRows = await run("readZip(new Blob([extractedBundle]), true)");
 const meta = innerRows.find(f => f.path === 'lifeboat.json');
 for (const name of ['download.ZIP', 'backup.lifeboat.zip']) {
   ctx.renamed = new File([ctx.extractedBundle], name);
   const recovered = await run('readProject([renamed])');
   assert.equal(recovered.transfer, false);
   assert.equal(recovered.manifest.omitted.length, 1);
   assert.deepEqual(recovered.original.meta, meta.bytes);
   assert.equal(recovered.original.size, ctx.renamed.size);
   assert.deepEqual(Array.from(recovered.files, f => f.path),
     ['目录/hello.txt', 'assets/image.bin', 'empty.txt']);
   assert.equal((await run("readProject([renamed, new File(['x'], 'note')])")).files[0].path, name);
   Object.defineProperty(ctx.renamed, 'webkitRelativePath', {value:'archive/'+name});
   assert.equal((await run('readProject([renamed])')).files[0].path, 'archive/'+name);
 }
 const row = (path, text) => ({path, bytes: new TextEncoder().encode(text)});
 const config = await readOuter([row('lifeboat.json', '{"schema":"tool.settings"}'),
   row('project/readme.txt', 'ordinary source')]);
 assert.ok(!config.manifest);
 assert.deepEqual(Array.from(config.files, f => f.path), ['lifeboat.json', 'project/readme.txt']);
 await assert.rejects(readOuter([...innerRows, row('extra.txt', 'x')]), /未声明文件/);
 await assert.rejects(readOuter([...innerRows, row('assets/', '')]), /目录条目/);
 await assert.rejects(readOuter([row('lifeboat.json', '{'), ...innerRows.filter(f => f !== meta)]));

 // The manifest does not consume one of the 5,000 project slots.
 const many = await run(`(async () => {
   const files = Array.from({length: MAXCOUNT}, (_, i) => entry('n'+i, new Uint8Array()));
   const {zip} = await pack(files, {name:'many', issues:[]}, false);
   return readProject([new File([zip], 'many.zip')]);
 })()`);
 assert.equal(many.files.length, 5000);
 assert.equal(many.transfer, false);
 const fullProject = Array.from({length:5000}, (_, i) => row('project/n'+i, ''));
 await assert.rejects(readOuter([...fullProject, row('notes.txt','')]), /文件过多/);
 await assert.rejects(readOuter([...fullProject, row('lifeboat.json','{}')]), /清单|文件过多/);

 const replace = (name, bytes) => entries.map(f => f.path === name ? {path:name,bytes} : f);
 const withRecord = text => readOuter(replace('handoff.json', new TextEncoder().encode(text)));
 await assert.rejects(withRecord('{"schema":"duplicate",'+JSON.stringify(rec).slice(1)), /重复/);
 await assert.rejects(withRecord(' '.repeat(256*1024+1)), /256 KiB/);
 await assert.rejects(withRecord(JSON.stringify({...rec,extra:true})), /迁移记录/);
 await assert.rejects(withRecord(JSON.stringify({...rec,context:{...rec.context,goal:'😀'.repeat(4001)}})), /迁移记录/);
 await assert.rejects(withRecord(JSON.stringify({...rec,verification:{...rec.verification,execution:'passed'}})), /验证声明/);
 await assert.rejects(withRecord(JSON.stringify({...rec,bundle:{...rec.bundle,bytes:1}})), /大小/);
 await assert.rejects(readOuter([...entries, {path:'other.txt',bytes:new Uint8Array()}]), /额外文件/);
 for (const missing of entries) {
   await assert.rejects(readOuter(entries.filter(f => f !== missing)), /不齐/);
 }

 // A valid sidecar digest on modified inner bytes must still fail the file-level check.
 const modified = await run(`(async()=>{
   const parts=await readZip(new Blob([inner]),true);
   parts.find(f=>f.path==='project/index.html').bytes[0]^=1;
   return new Uint8Array(await writeZip(parts).arrayBuffer());
 })()`);
 const rebound = {...rec,bundle:{...rec.bundle,bytes:modified.length,
   sha256:crypto.createHash('sha256').update(modified).digest('hex')}};
 const altered = replace('project.lifeboat',modified).map(f=>f.path==='handoff.json'
   ? {path:f.path,bytes:new TextEncoder().encode(JSON.stringify(rebound))}:f);
 await assert.rejects(readOuter(altered), /SHA-256 或长度校验失败/);
 ctx.damaged = new File([modified], 'renamed.zip');
 await assert.rejects(run('readProject([damaged])'), /SHA-256 或长度校验失败/);

 // Keep the integration fail-closed even for a stale or inconsistent UI selection.
 run("const shareFiles=[entry('public', enc.encode('public')),entry('.env',enc.encode('other')),entry('archive.zip',enc.encode('other'))];const shareReport=scan(shareFiles,'private');");
 for (const path of ['missing','.env','archive.zip']) {
   ctx.hiddenPath = path;
   await assert.rejects(run("verifiedSelection(shareFiles,shareReport,new Set(['public',hiddenPath]))"), /不允许分享/);
 }
 await assert.rejects(run("verifiedSelection(shareFiles,shareReport,new Set())"), /先选择/);
 await assert.rejects(run("verifiedSelection([{...shareFiles[0],size:MAXZIP}],shareReport,new Set(['public']))"), /80 MiB/);
 const only = await run("(async()=>readZip(await verifiedSelection(shareFiles,shareReport,new Set(['public']))))()");
 assert.deepEqual(Array.from(only, f => f.path),['public']);
 // Keep single nested archives and file selections opaque.
 const single = await readOuter(entries.filter(f=>f.path==='project.lifeboat'));
 assert.equal(single.files[0].path,'project.lifeboat');
 ctx.selection = entries.map(f=>new File([f.bytes],f.path));
 const separate = await run('readProject(selection)');
 assert.equal(separate.files.length,3);
 assert.ok(!separate.manifest);
 const folder = new File([out.zip],'transfer.zip');
 Object.defineProperty(folder,'webkitRelativePath',{value:'backup/transfer.zip'});
 ctx.folder = folder;
 assert.equal((await run('readProject([folder])')).files[0].path,'backup/transfer.zip');
 // A normal browser export can cross the ZIP limit on notes and headers alone.
 const large = await run(`(async () => {
   const files = [entry('data.bin', new Uint8Array(MAXZIP - 1024))];
   const {zip, record} = await makeTransfer(files, scan(files, 'example'), {});
   const project = await readProject([new File([zip], 'large.zip')]);
   return [zip.size > MAXZIP, record.bundle.bytes <= MAXZIP, project.transfer,
     project.files.length, project.files[0].path, project.files[0].size === MAXZIP - 1024];
 })()`);
 assert.deepEqual(Array.from(large), [true, true, true, 1, 'data.bin', true]);
 // Reject the outer limit before reading. Check the special directory rules
 // on small archives so negative cases don't need full-size allocations.
 await assert.rejects(run("readProject([{name:'large.zip',size:81*1024*1024+1}])"), /81 MiB/);
 const checkDirectory = async rows => {
   ctx.rows = rows;
   return run("(async()=>transferDirectory(await writeZip(rows).arrayBuffer()))()");
 };
 assert.equal((await checkDirectory(entries)).length, 3);
 await assert.rejects(checkDirectory([row('readme',''), row('a',''), row('b','')]), /80 MiB/);
 await assert.rejects(checkDirectory([...entries, row('extra/', '')]), /80 MiB/);
 await assert.rejects(checkDirectory(entries.slice(0,2)), /80 MiB/);
 for (const name of ['HANDOFF.md','handoff.json']) {
   await assert.rejects(checkDirectory(replace(name,new Uint8Array(256*1024+1))), /256 KiB/);
 }
 ctx.comment = new Uint8Array(await out.zip.arrayBuffer());
 ctx.comment[ctx.comment.length-2] = 1;
 await assert.rejects(run("(async()=>transferDirectory(await new Blob([comment,'x']).arrayBuffer()))()"), /80 MiB/);
 if(process.argv[2]){fs.mkdirSync(process.argv[2],{recursive:true});for(const [n,b] of Object.entries(byName))fs.writeFileSync(path.join(process.argv[2],n),b)}
 console.log('PASS handoff: direct ZIP import, inner tamper rejection, exact archive binding, note round-trip, secret omission, status boundaries, validation');
})().catch(e=>{console.error(e);process.exit(1)});
