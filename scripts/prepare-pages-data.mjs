// Import only already-public recovery data into an ephemeral Pages build.
// Never read private D1 exports, local SQLite files, or API credentials.
import {mkdir, mkdtemp, readFile, rename, rm, stat, writeFile} from 'node:fs/promises';
import {resolve, dirname, join} from 'node:path';
import {pathToFileURL} from 'node:url';

export const publicPreview = 'https://sonar-recovery-preview.sonar-websub-receiver.workers.dev/';
export const requiredFiles = ['catalog.json', 'latest.json', 'live.json', 'chzzk-live.json'];
export function validatePagesData(name, raw) {
  const data = JSON.parse(raw);
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error(`${name}: expected object`);
  if (name === 'catalog.json') {
    for (const key of ['groups', 'members', 'channels']) {
      if (!Array.isArray(data[key]) || !data[key].length) throw new Error(`${name}: missing/empty ${key}`);
    }
  } else if (!Array.isArray(data.items)) throw new Error(`${name}: missing items array`);
  return data;
}
export async function preparePagesData({sourceDir, outputDir = 'public/data', fetcher = fetch} = {}) {
  const target = resolve(outputDir);
  if (await stat(target).then(()=>true, e=>{if(e.code==='ENOENT') return false; throw e;})) {
    throw new Error('Refusing to overwrite existing service data: '+target);
  }
  await mkdir(dirname(target), {recursive:true});
  const staging = await mkdtemp(join(dirname(target), '.pages-data-'));
  try {
    for (const name of requiredFiles) {
      let raw;
      if (sourceDir) raw = await readFile(join(sourceDir,name), 'utf8');
      else {
        const res = await fetcher(new URL('data/'+name,publicPreview), {signal:AbortSignal.timeout(60000),redirect:'error'});
        if (!res.ok) throw new Error(`${name}: HTTP ${res.status}`);
        raw = await res.text();
      }
      const data = validatePagesData(name,raw);
      await writeFile(join(staging,name),raw);
      console.log(`${name}: ${Buffer.byteLength(raw)} bytes; ${data.updatedAt || 'no timestamp'}`);
    }
    await rename(staging,target);
  } finally {await rm(staging,{recursive:true,force:true});}
}
if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const args = process.argv.slice(2);
  const options = {};
  for (let i=0;i<args.length;i+=2) {
    const key = {'--from-directory':'sourceDir','--output':'outputDir'}[args[i]];
    if (!key || !args[i+1]) throw new Error('Usage: prepare-pages-data.mjs [--from-directory DIR] [--output DIR]');
    options[key]=args[i+1];
  }
  await preparePagesData(options);
}
