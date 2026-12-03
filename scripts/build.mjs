import { mkdir, cp, rm, readFile, writeFile } from 'node:fs/promises';
import { relative } from 'node:path';
import { createHash } from 'node:crypto';
const localPreview = process.argv.includes('--local-collections');
const output = localPreview ? 'dist-local' : 'dist';
const privateImages = 'curated-outfits/2026-12-03-collections';
await rm(output, { recursive: true, force: true });
await mkdir(`${output}/data`, { recursive: true });
for (const file of ['index.html', 'styles.css', 'studio.css', 'studio-core.js', 'studio-ui.js', 'model-settings.js', 'tool-dialogs.js', 'curated-outfits-core.js', 'drive-private.js', 'local-collections.js', 'curated-outfits.js', 'personal-library.js', 'app.js', 'engine.js', 'favicon.svg', 'library-binding.js', 'reference-gallery.js', 'reference-categories.js', 'reference-search.js', 'reference-assets.js', 'cross-library-search.js']) await cp(file, `${output}/${file}`);
for (const file of ['references.js', 'hairstyles.js', 'bound-libraries.js', 'bound-libraries.json', 'library-manifest.json', 'male-libraries.js', 'male-libraries.json']) await cp(`data/${file}`, `${output}/data/${file}`);
await cp('data/curated-outfits',`${output}/data/curated-outfits`,{recursive:true});
await cp('assets', `${output}/assets`, {
  recursive: true,
  filter: source => localPreview || relative('assets', source) !== privateImages,
});

await cp('THIRD_PARTY_NOTICES.md', `${output}/THIRD_PARTY_NOTICES.md`);

// Version URLs by actual content so a returning browser cannot mix deployments.
let html = await readFile(`${output}/index.html`, 'utf8');
for (const file of ['styles.css', 'studio.css', 'studio-core.js', 'studio-ui.js', 'model-settings.js', 'tool-dialogs.js', 'curated-outfits-core.js', 'drive-private.js', 'local-collections.js', 'curated-outfits.js', 'personal-library.js', 'app.js', 'engine.js', 'library-binding.js', 'reference-gallery.js', 'reference-categories.js', 'reference-search.js', 'reference-assets.js', 'cross-library-search.js', 'data/references.js', 'data/hairstyles.js', 'data/bound-libraries.js', 'data/male-libraries.js']) {
  const digest = createHash('sha256').update(await readFile(`${output}/${file}`)).digest('hex').slice(0, 12);
  html = html.replaceAll(`"${file}"`, `"${file}?v=${digest}"`);
}
await writeFile(`${output}/index.html`, html);
console.log(`Built ${localPreview ? 'local preview' : 'public site'} in ${output}/.`);
