import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, readFile, rm, stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {preparePagesData, requiredFiles, publicPreview} from '../scripts/prepare-pages-data.mjs';
const fixture = name => JSON.stringify(name==='catalog.json'?{groups:[{}],members:[{}],channels:[{}]}:{items:[]});
async function temp(t){const dir=await mkdtemp(join(tmpdir(),'sonar-pages-')); t.after(()=>rm(dir,{recursive:true,force:true}));return join(dir,'data');}
test('only known public files are imported and preserved',async t=>{
  const outputDir=await temp(t); const seen=[];
  await preparePagesData({outputDir,fetcher:async url=>{seen.push(url.href);return new Response(fixture(url.pathname.split('/').at(-1)));}});
  assert.deepEqual(seen,requiredFiles.map(n=>publicPreview+'data/'+n));
  for(const name of requiredFiles) assert.equal(await readFile(join(outputDir,name),'utf8'),fixture(name));
  await assert.rejects(preparePagesData({outputDir}),/Refusing to overwrite/);
});
test('malformed response blocks publication without partial output',async t=>{
  const outputDir=await temp(t);
  await assert.rejects(preparePagesData({outputDir,fetcher:async url=>new Response(url.pathname.endsWith('live.json')?'<!doctype html>':fixture(url.pathname.split('/').at(-1)))}));
  await assert.rejects(stat(outputDir),{code:'ENOENT'});
});
test('HTTP failure blocks publication',async t=>{
  const outputDir=await temp(t);
  await assert.rejects(preparePagesData({outputDir,fetcher:async()=>new Response('',{status:404})}),/HTTP 404/);
  await assert.rejects(stat(outputDir),{code:'ENOENT'});
});
