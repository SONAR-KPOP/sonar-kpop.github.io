// Prevent a source-only checkout from silently replacing a data-backed site.
import { readFileSync } from 'node:fs';
const base = new URL('../public/data/', import.meta.url);
const required = ['catalog.json','latest.json','live.json','chzzk-live.json'];
let failed = false;
for (const name of required) {
  try {
    const value = JSON.parse(readFileSync(new URL(name, base), 'utf8'));
    if (!value || typeof value !== 'object') throw new Error('not a JSON object or array');
    if (name === 'catalog.json' && (!Array.isArray(value.groups) || !value.groups.length)) throw new Error('empty/missing groups');
  } catch (error) {
    console.error(`Service data guard: ${name}: ${error.message}`);
    failed = true;
  }
}
if (failed) {
  console.error('Deployment blocked: local service export is missing or invalid. Do not commit data to Git.');
  process.exitCode = 1;
} else console.log('Minimum service data present; this does not certify a complete production dataset.');
