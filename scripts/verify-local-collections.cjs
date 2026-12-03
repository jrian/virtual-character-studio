// Local-only verification: files are gitignored, so this script is meant for the
// owner's machine or a local build, not for CI after a clean clone.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..');const doc=require('../data/curated-outfits/local-collections.json');
let failed=0;
for(const row of doc.items){
  const file=path.join(root,row.image);
  if(!fs.existsSync(file)){console.error('MISSING',row.id,row.image);failed++;continue;}
  const bytes=fs.readFileSync(file);
  const hash=crypto.createHash('sha256').update(bytes).digest('hex');
  if(hash!==row.sha256){console.error('HASH',row.id,hash);failed++;continue;}
  console.log('OK',row.id,row.platform,row.sha256.slice(0,12),bytes.length+' bytes');
}
if(failed){console.error('FAIL',failed,'of',doc.items.length);process.exitCode=1;}
else console.log('PASS',doc.items.length,'local collection files verified');
