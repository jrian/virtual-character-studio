const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const doc=require('../data/curated-outfits/local-collections.json');const c=require('../curated-outfits-core');
const root=path.join(__dirname,'..'),base='assets/curated-outfits/2026-12-03-collections/';

test('local collection manifest keeps six private-local rows with direct local images',()=>{
  assert.equal(doc.items.length,6);
  assert.equal(new Set(doc.items.map(r=>r.id)).size,6);
  assert.equal(doc.items.filter(r=>r.platform==='pinterest').length,1);
  assert.equal(doc.items.filter(r=>r.platform==='behance').length,5);
  for(const r of doc.items){
    assert.match(r.id,/^[a-z0-9][a-z0-9:_-]{2,120}$/);
    assert.equal(r.status,'active');assert.equal(r.private,true);assert.equal(r.localOnly,true);
    assert.equal(r.rights.display,'private-local');assert.equal(r.rights.aiAllowed,false);assert.equal(r.rights.license,'unverified');
    assert.match(r.sourceUrl,/^https:\/\//);assert.ok(r.discovery.url.startsWith('https://'));
    assert.ok(r.provenance.originalImageUrl.startsWith('https://'));
    assert.equal(r.image,base+r.localImage);
    assert.match(r.localImage,/^[a-z0-9-]+\.(?:jpg|png)$/);
    assert.ok(!r.image.includes('..')&&!r.thumb.includes('..'));
    assert.match(r.sha256,/^[a-f0-9]{64}$/);
    for(const k of ['domains','types','styles'])assert.ok(r[k].length&&r[k].every(x=>Object.hasOwn(c.taxonomy[k],x)),r.id+' '+k);
    assert.equal(r.review.status,'image-reviewed');assert.ok(r.review.note);assert.ok(r.review.licenseReview);
    const file=path.join(root,r.image);
    if(fs.existsSync(file)){const bytes=fs.readFileSync(file);assert.ok(bytes.length>0);assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),r.sha256);}
  }
});

test('local collection rows support type, style and keyword intersections',()=>{
  const rows=doc.items;
  assert.equal(c.filter(rows,{media:'images'}).length,6);
  assert.equal(c.filter(rows,{type:'onepiece'}).length,3);
  assert.equal(c.filter(rows,{style:'cyber'}).length,2);
  assert.equal(c.filter(rows,{type:'onepiece',style:'cyber'}).length,2);
  assert.equal(c.filter(rows,{query:'收藏夹'}).length,6);
  assert.equal(c.filter(rows,{query:'Behance 收藏夹'}).length,5);
  assert.equal(rows.filter(r=>r.rights.aiAllowed).length,0);
  assert.equal(rows.filter(r=>r.rights.display==='redistributable').length,0);
});

test('Pinterest source points to the individual image while original authorship remains unconfirmed',()=>{
  const pin=doc.items.find(row=>row.platform==='pinterest');
  assert.equal(pin.sourceUrl,pin.provenance.originalImageUrl);
  assert.equal(pin.provenance.pinId,null);
  assert.equal(pin.provenance.originalWorkUrl,null);
  assert.equal(pin.authorType,'collector');
  assert.notEqual(pin.sourceUrl,pin.discovery.url);
});

test('restricted collection files cannot be reused as public images or thumbnails in imports',()=>{
  const privateImage=doc.items[0].image;
  const record={...doc.items[0],rights:{display:'redistributable',aiAllowed:true,license:'CC0',evidenceUrl:'https://example.org/license'}};
  const publicPath='assets/curated-outfits/public-batch/other.jpg';
  for(const [image,thumb] of [[privateImage,publicPath],[publicPath,privateImage]]){
    const errors=c.validate({...record,image,thumb});
    assert.ok(errors.some(message=>message.includes('私人收藏夹图片')));
  }
  assert.deepEqual(c.validate({...record,image:publicPath,thumb:publicPath}),[]);
});
