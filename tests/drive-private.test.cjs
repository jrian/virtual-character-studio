const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const core=require('../curated-outfits-core');
const data=require('../data/curated-outfits/drive-private.json');
const items=data.items;

test('private Drive index has 12 source-linked records and no hosted image paths',()=>{
 assert.equal(data.folderId,'1Q7-fgXDQbP4JAjC9E14rNW1e7PF4N40r');
 assert.equal(items.length,12);
 assert.equal(new Set(items.map(x=>x.id)).size,12);
 assert.equal(new Set(items.map(x=>x.driveFileId)).size,12);
 assert.equal(items.filter(x=>x.platform==='pinterest').length,6);
 assert.equal(items.filter(x=>x.platform==='behance').length,6);
 for(const r of items){
  assert.equal(r.batchId,'2026-12-02-private-drive');
  assert.equal(r.status,'active');
  assert.equal(r.private,true);
  assert.equal(r.localOnly,true);
  assert.equal(r.rights.display,'private-local');
  assert.equal(r.rights.aiAllowed,false);
  assert.equal(r.rights.license,'unverified');
  assert.equal(r.review.status,'image-reviewed');
  assert.equal(r.authorType,r.platform==='pinterest'?'collector':'behance-creator');
  if(r.platform==='pinterest')assert.ok(r.authorNote.includes('原拍摄者'));
  assert.match(r.driveFileId,/^[A-Za-z0-9_-]{10,200}$/);
  assert.equal(r.driveParentId,data.folderId);
  assert.equal(r.driveMimeType,r.mime);
  assert.match(r.sha256,/^[a-f0-9]{64}$/);
  assert.ok(Number.isInteger(r.bytes)&&r.bytes>0);
  assert.ok(!r.image&&!r.thumb,'private images must not be committed as hosted paths');
  assert.ok(core.safeURL(r.sourceUrl));
  assert.ok(core.safeURL(r.originalImageUrl));
  for(const key of ['domains','types','styles'])assert.ok(r[key].length&&r[key].every(v=>Object.hasOwn(core.taxonomy[key],v)),`${r.id} ${key}`);
 }
 const serialized=JSON.stringify(data);
 assert.ok(!serialized.includes('localPath'));
 assert.ok(!serialized.includes('.local-data'));
 assert.ok(!/access_token|refresh_token|client_secret/i.test(serialized));
});

test('private records participate in type/style/media filtering without claiming redistribution',()=>{
 assert.equal(core.filter(items,{media:'images'}).length,0);
 assert.equal(core.filter(items,{media:'sources'}).length,12);
 assert.equal(core.filter(items,{type:'onepiece'}).length,5);
 assert.equal(core.filter(items,{style:'traditional'}).length,4);
 assert.equal(core.filter(items,{query:'私人参考'}).length,12);
 assert.equal(core.filter(items,{query:'Pinterest'}).length,6);
 assert.equal(core.filter(items,{type:'outerwear',style:'avantgarde'}).length,4);
 assert.ok(items.every(r=>r.rights.display!=='redistributable'));
});

test('local hash check script reads only private cache and never reports a mismatch',()=>{
 const root=path.join(__dirname,'..');
 const cache=path.join(root,'.local-data/drive-outfits/images');
 if(!fs.existsSync(cache)){
  assert.ok(true,'private cache not present in this checkout; hash check is a local-only test');
  return;
 }
 const crypto=require('node:crypto');
 for(const r of items){
  const file=path.join(cache,r.driveFileName);
  assert.ok(fs.existsSync(file),r.driveFileName);
  const bytes=fs.readFileSync(file);
  assert.equal(bytes.length,r.bytes);
  assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),r.sha256);
 }
});
