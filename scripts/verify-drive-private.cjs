// Local-only integrity check. Reads private metadata and, when present, the
// downloaded cache + Drive upload result; never uploads or prints credentials.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..');
const batch=JSON.parse(fs.readFileSync(path.join(root,'data/curated-outfits/drive-private.json'),'utf8'));
const records=batch.items;
const cache=path.join(root,'.local-data/drive-outfits/images');
const uploaded=path.join(root,'.local-data/drive-outfits/uploaded-drive-files.json');
let errors=0;
function fail(message){errors++;console.error('FAIL',message);}
if(records.length!==12)fail('expected 12 records, got '+records.length);
if(new Set(records.map(r=>r.id)).size!==records.length)fail('duplicate record ids');
if(new Set(records.map(r=>r.driveFileId)).size!==records.length)fail('duplicate Drive file ids');
for(const r of records){
 if(!/^[A-Za-z0-9_-]{10,200}$/.test(r.driveFileId||''))fail(r.id+' missing/invalid Drive fileId');
 if(r.driveParentId!==batch.folderId)fail(r.id+' parent id mismatch');
 if(r.rights?.display!=='private-local'||r.rights?.aiAllowed!==false)fail(r.id+' rights must stay private/no-AI');
 if(r.image||r.thumb)fail(r.id+' must not contain a hosted image path');
 if(!fs.existsSync(cache))continue;
 const file=path.join(cache,r.driveFileName);
 if(!fs.existsSync(file)){fail(r.id+' missing local cache '+r.driveFileName);continue;}
 const bytes=fs.readFileSync(file);
 if(bytes.length!==r.bytes)fail(r.id+' byte count mismatch');
 const hash=crypto.createHash('sha256').update(bytes).digest('hex');
 if(hash!==r.sha256)fail(r.id+' sha256 mismatch');
}
if(fs.existsSync(uploaded)){
 const up=JSON.parse(fs.readFileSync(uploaded,'utf8'));
 const files=new Map(up.files.filter(x=>x.success).map(x=>[path.basename(x.localPath),x]));
 for(const r of records){
  const f=files.get(r.driveFileName);
  if(!f)fail(r.id+' missing uploaded Drive result');
  else if(f.id!==r.driveFileId||f.parent_id!==batch.folderId)fail(r.id+' Drive result mismatch');
 }
}
if(errors)process.exitCode=1;
else console.log(`PASS: ${records.length} records; unique fileIds; ${fs.existsSync(cache)?'local hashes verified':'no local cache, hashes skipped'}; ${fs.existsSync(uploaded)?'upload result IDs verified':'upload result absent'}.`);
