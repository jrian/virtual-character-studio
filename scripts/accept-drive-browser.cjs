// Real browser acceptance against the local server. No route/fixture/mock.
// Fresh context and port 4201 only; does not touch localhost:4173.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_PATH || 'playwright');

const BASE = process.env.DRIVE_ACCEPT_BASE || 'http://127.0.0.1:4201/';
const OUT = path.resolve(__dirname, '..', '.local-data/drive-outfits/live-browser-acceptance.json');
const SHOT = path.resolve(__dirname, '..', '.local-data/drive-outfits/live-browser.png');
const SHOT12 = path.resolve(__dirname, '..', '.local-data/drive-outfits/live-browser-12.png');
const SHOT_MODAL = path.resolve(__dirname, '..', '.local-data/drive-outfits/live-browser-modal.png');

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  });
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}, reducedMotion: 'reduce'});
  const page = await context.newPage();
  const errors = [];
  const privateResponses = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => {
    if (response.url().includes('/api/private-outfits')) privateResponses.push(response.status());
  });

  async function openCurated() {
    await page.locator('#visual-start').click();
    await page.locator('[data-gallery-mode=outfit]').click();
    const details = page.locator('#outfit-browser details.curated-browser');
    if (!await details.evaluate(element => element.open)) await details.locator('summary').click();
    await page.waitForFunction(() => {
      const notes = [...document.querySelectorAll('#outfit-browser details.curated-browser > p.field-note')];
      return notes.some(note => /本机可看 12 张/.test(note.textContent || ''));
    }, {timeout: 30000});
  }

  await page.goto(BASE, {waitUntil: 'domcontentloaded'});
  await openCurated();
  assert.ok(privateResponses.every(status => status === 200), 'private API responses must be 200');

  await page.locator('#curated-query').fill('私人参考');
  await page.waitForFunction(() => document.querySelectorAll('#curated-grid .personal-image img').length === 12, {timeout: 30000});
  for (const image of await page.locator('#curated-grid .personal-image img').all()) {
    await image.scrollIntoViewIfNeeded();
  }
  await page.waitForFunction(() => {
    const images = [...document.querySelectorAll('#curated-grid .personal-image img')];
    return images.length === 12 && images.every(image => image.complete && image.naturalWidth > 0);
  }, {timeout: 60000});
  assert.equal(await page.locator('#curated-grid .personal-image').count(), 12);
  const imageResults = await page.locator('#curated-grid .personal-image img').evaluateAll(images => images.map(image => ({
    src: image.getAttribute('src'),
    naturalWidth: image.naturalWidth,
    naturalHeight: image.naturalHeight,
  })));
  await page.screenshot({path: SHOT12, fullPage: true});

  // Type + style intersection: onepiece + traditional = 3 private records.
  await page.locator('#curated-types').selectOption('onepiece');
  await page.locator('#curated-styles').selectOption('traditional');
  await page.waitForFunction(() => document.querySelectorAll('#curated-grid .personal-image').length === 3, {timeout: 15000});
  assert.ok((await page.locator('#curated-status').textContent()).includes('匹配 3 条'));
  await page.locator('#curated-types').selectOption('');
  await page.locator('#curated-styles').selectOption('');

  // Pinterest collector label, modal open and Escape close. Combine with the
  // private tag so public Pinterest records cannot inflate the count.
  await page.locator('#curated-query').fill('私人参考 Pinterest');
  await page.waitForFunction(() => document.querySelectorAll('#curated-grid .personal-image').length === 6, {timeout: 15000});
  await page.locator('#curated-grid .personal-image').first().getByRole('button', {name: '放大查看'}).click();
  await page.locator('.image-dialog').waitFor({state: 'visible'});
  await page.waitForFunction(() => {
    const image = document.querySelector('.image-dialog img');
    return image && image.complete && image.naturalWidth > 0;
  }, {timeout: 30000});
  const modalText = await page.locator('.image-dialog').innerText();
  assert.ok(modalText.includes('收藏者/来源账号'), 'collector label must be visible');
  assert.ok(modalText.includes('原图不传 AI'), 'AI restriction must be visible');
  await page.screenshot({path: SHOT_MODAL});
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.image-dialog').isVisible(), false);

  // Select via the existing tag-only path; selection must survive closing/reopening.
  await page.locator('#curated-grid .personal-image').first().getByRole('button', {name: '放大查看'}).click();
  await page.locator('.image-dialog').waitFor({state: 'visible'});
  assert.equal(await page.locator('.image-dialog-actions button').first().innerText(), '使用服装标签（原图不传 AI）');
  await page.locator('.image-dialog-actions button').first().click();
  await page.waitForFunction(() => {
    const toast = document.querySelector('#toast');
    return toast && /已加入服装参考标签/.test(toast.textContent || '');
  }, {timeout: 15000});
  await page.locator('#visual-dialog [data-dialog-close]').click();
  await page.waitForFunction(() => !document.querySelector('#visual-dialog')?.open);
  await page.locator('#visual-start').click();
  await page.locator('[data-gallery-mode=outfit]').click();
  const details = page.locator('#outfit-browser details.curated-browser');
  if (!await details.evaluate(element => element.open)) await details.locator('summary').click();
  await page.locator('#curated-query').fill('私人参考 Pinterest');
  await page.waitForFunction(() => document.querySelectorAll('#curated-grid .personal-image').length === 6, {timeout: 15000});
  assert.ok((await page.locator('#curated-grid').innerText()).includes('已选参考'), 'selection must persist');

  // Cross-library search sees all 12 private references.
  await page.locator('[data-gallery-mode=cross]').click();
  await page.locator('#cross-search').fill('私人参考');
  await page.waitForFunction(() => document.querySelector('#cross-status')?.textContent.includes('匹配 12 张'), {timeout: 30000});
  assert.equal(await page.locator('#cross-gallery .reference-card').count(), 6);
  await page.locator('#cross-gallery .reference-zoom').first().click();
  await page.locator('.image-dialog').waitFor({state: 'visible'});
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.image-dialog').isVisible(), false);

  fs.mkdirSync(path.dirname(OUT), {recursive: true});
  await page.screenshot({path: SHOT, fullPage: true});
  const report = {
    live: true,
    generatedAt: new Date().toISOString(),
    base: BASE,
    checks: ['12 real Drive images loaded', 'onepiece+traditional=3', 'collector label', 'modal open/Escape',
             'tag-only selection retained', 'cross-library 12', 'no page errors'],
    privateApiStatuses: privateResponses,
    images: imageResults,
    screenshots: [SHOT12, SHOT_MODAL, SHOT],
    errors,
  };
  fs.writeFileSync(OUT, JSON.stringify(report, null, 2) + '\n');
  assert.equal(errors.length, 0, errors.join('\n'));
  console.log('PASS: real browser acceptance; screenshot ' + SHOT);
  await browser.close();
})().catch(error => {
  console.error('FAIL: ' + (error.stack || error.message || error));
  process.exitCode = 1;
});
