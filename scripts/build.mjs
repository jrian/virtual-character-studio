import { mkdir, cp, rm, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
await rm('dist', { recursive: true, force: true });
await mkdir('dist/data', { recursive: true });
for (const file of ['index.html', 'styles.css', 'studio.css', 'studio-core.js', 'studio-ui.js', 'model-settings.js', 'tool-dialogs.js', 'curated-outfits-core.js', 'drive-private.js', 'local-collections.js', 'curated-outfits.js', 'personal-library.js', 'app.js', 'engine.js', 'favicon.svg', 'library-binding.js', 'reference-gallery.js', 'reference-categories.js', 'reference-search.js', 'reference-assets.js', 'cross-library-search.js']) await cp(file, `dist/${file}`);
for (const file of ['references.js', 'hairstyles.js', 'bound-libraries.js', 'bound-libraries.json', 'library-manifest.json', 'male-libraries.js', 'male-libraries.json']) await cp(`data/${file}`, `dist/data/${file}`);
console.log('Built static site in dist/. No credentials, design contracts or development files included.');

await cp('data/curated-outfits','dist/data/curated-outfits',{recursive:true});
await cp('assets', 'dist/assets', { recursive: true });

await cp('THIRD_PARTY_NOTICES.md', 'dist/THIRD_PARTY_NOTICES.md');

// Version URLs by actual content so a returning browser cannot mix deployments.
let html = await readFile('dist/index.html', 'utf8');
for (const file of ['styles.css', 'studio.css', 'studio-core.js', 'studio-ui.js', 'model-settings.js', 'tool-dialogs.js', 'curated-outfits-core.js', 'drive-private.js', 'local-collections.js', 'curated-outfits.js', 'personal-library.js', 'app.js', 'engine.js', 'library-binding.js', 'reference-gallery.js', 'reference-categories.js', 'reference-search.js', 'reference-assets.js', 'cross-library-search.js', 'data/references.js', 'data/hairstyles.js', 'data/bound-libraries.js', 'data/male-libraries.js']) {
  const digest = createHash('sha256').update(await readFile(`dist/${file}`)).digest('hex').slice(0, 12);
  html = html.replaceAll(`"${file}"`, `"${file}?v=${digest}"`);
}
await writeFile('dist/index.html', html);
