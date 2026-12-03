// Real local-server acceptance. It only talks to 127.0.0.1/localhost and does
// not read the downloaded candidate cache. Run after OAuth is configured.
const http = require('node:http');
const https = require('node:https');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

const BASE = (process.env.DRIVE_ACCEPT_BASE || 'http://127.0.0.1:4201').replace(/\/$/, '');
const MAX = 20 * 1024 * 1024;

function fetchBuffer(pathname) {
  const url = new URL(pathname, BASE + '/');
  if (!['127.0.0.1', 'localhost'].includes(url.hostname)) throw Error('acceptance only allows localhost');
  const client = url.protocol === 'https:' ? https : http;
  return new Promise((resolve, reject) => {
    const req = client.get(url, { timeout: 30000 }, res => {
      const chunks = [];
      let size = 0;
      res.on('data', chunk => {
        size += chunk.length;
        if (size > MAX) {
          req.destroy(new Error('response too large'));
          return;
        }
        chunks.push(chunk);
      });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
  });
}

function mimeOf(body) {
  if (body.subarray(0, 3).toString('hex') === 'ffd8ff') return 'image/jpeg';
  if (body.subarray(0, 8).toString('hex') === '89504e470d0a1a0a') return 'image/png';
  if (body.subarray(0, 4).toString('ascii') === 'RIFF' && body.subarray(8, 12).toString('ascii') === 'WEBP') return 'image/webp';
  return '';
}

(async () => {
  const listingResponse = await fetchBuffer('/api/private-outfits');
  assert.equal(listingResponse.status, 200, 'private listing must return 200');
  const listing = JSON.parse(listingResponse.body.toString('utf8'));
  assert.equal(listing.configured, true, 'server must be configured');
  assert.equal(listing.authorized, true, 'server must be authorized');
  assert.equal(listing.available, 12, '12 Drive images must be available');
  assert.equal(listing.items.length, 12, '12 metadata records expected');
  const results = [];
  for (const item of listing.items) {
    assert.equal(item.available, true, item.id + ' must be available');
    assert.ok(item.image?.startsWith('/api/private-outfits/media/'), item.id + ' must use local media endpoint');
    const media = await fetchBuffer(item.image);
    assert.equal(media.status, 200, item.id + ' media must return 200');
    const mime = mimeOf(media.body);
    assert.ok(['image/jpeg', 'image/png', 'image/webp'].includes(mime), item.id + ' must be a real image');
    assert.equal(mime, item.mime, item.id + ' mime mismatch');
    assert.equal(String(media.headers['content-type'] || '').split(';')[0], mime, item.id + ' content-type mismatch');
    assert.equal(media.body.length, item.bytes, item.id + ' byte count mismatch');
    const hash = crypto.createHash('sha256').update(media.body).digest('hex');
    assert.equal(hash, item.sha256, item.id + ' sha256 mismatch');
    assert.ok(item.driveFileId && /^[A-Za-z0-9_-]{10,200}$/.test(item.driveFileId), item.id + ' driveFileId missing');
    results.push({id: item.id, driveFileId: item.driveFileId, sha256: hash, bytes: media.body.length, mime});
  }
  assert.equal(new Set(results.map(x => x.sha256)).size, 12, '12 distinct hashes expected');
  const report = {
    live: true,
    generatedAt: new Date().toISOString(),
    base: BASE,
    configured: listing.configured,
    authorized: listing.authorized,
    available: listing.available,
    count: results.length,
    results,
  };
  const out = path.resolve(__dirname, '..', '.local-data/drive-outfits/live-acceptance.json');
  fs.mkdirSync(path.dirname(out), {recursive: true});
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + '\n');
  console.log(`PASS: real local Drive API returned ${results.length} images; all media bytes, MIME and SHA-256 verified.`);
  console.log('Report: ' + out);
})().catch(error => {
  console.error('FAIL: ' + (error.message || error));
  process.exitCode = 1;
});
