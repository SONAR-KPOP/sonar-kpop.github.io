import test from 'node:test';import assert from 'node:assert/strict';import {heatmapRows,contentPoints,contentPca,matrixCells,matrixYear,agencyGroupCounts,personMatrixAgency,treemap} from '../src/visual-insights.js';
test('weekly heatmap places newest first and keeps missing distinct from observed positive',()=>{const d={asOf:'2026-12-06T12:00:00Z',artists:[{artistId:'a',series:[{date:'2026-12-01',observedUploads:3}]}]};const r=heatmapRows(d,[{id:'a',name:'A'}],2);assert.deepEqual(r.weeks,['2026-11-30','2026-11-23']);assert.deepEqual(r.rows[0].bins,[3,null]);});
test('composition excludes inferred and unknown, PCA finite',()=>{const artists=[{id:'a',name:'A'},{id:'b',name:'B'},{id:'c',name:'C'}];const d={artists:artists.map((a,i)=>({artistId:a.id,windows:{90:{types:{music:10-i*4,radio:i*4,externalInferred:100}}}}))};const p=contentPoints(d,artists);assert.equal(p.length,3);assert.equal(p[0].n,10);const r=contentPca(p);assert.equal(r.points.length,3);assert.ok(r.points.every(p=>Number.isFinite(p.x)&&Number.isFinite(p.y)));assert.ok(r.variance[0]>.99);});
test('matrix preserves unknown and exact counts; treemap area proportional',()=>{const rows=[{x:'a',y:1},{x:'a',y:1},{x:null,y:1}];const m=matrixCells(rows,'x','y');assert.equal(m.groups.get(JSON.stringify(['a','1'])).length,2);assert.ok(m.xs.includes('미확인'));const t=treemap([{name:'a',items:[1,2]},{name:'b',items:[3]}],0,0,300,100);assert.equal(t[0].w*t[0].h,20000);});

test('matrix years newest first on both axes, unknown last and future years rejected',()=>{
 const rows=[{birth:'2000',debut:'2020'},{birth:'2008',debut:'2026'},{birth:null,debut:null}];
 const m=matrixCells(rows,'birth','debut');
 assert.deepEqual(m.xs,['2008','2000','미확인']);assert.deepEqual(m.ys,['2026','2020','미확인']);
 assert.equal(matrixYear('2626-01-01','2026-12-06'),null);assert.equal(matrixYear('2008-02-03','2026-12-06'),'2008');
});
test('dual nationality counts once per country and no combination labels',()=>{
 const rows=[{nation:['대한민국','미국','미국'],debut:'2025'},{nation:['대한민국'],debut:'2025'},{nation:[],debut:'2025'}];
 const m=matrixCells(rows,'nation','debut');
 assert.equal(m.groups.get(JSON.stringify(['대한민국','2025'])).length,2);assert.equal(m.groups.get(JSON.stringify(['미국','2025'])).length,1);
 assert.equal(m.groups.get(JSON.stringify(['미확인','2025'])).length,1);
 const diagonal=matrixCells(rows,'nation','nation');assert.equal(diagonal.groups.has(JSON.stringify(['대한민국','미국'])),false);
});
test('agency buckets use unique group counts, not solo/member counts; group fallback is current only',()=>{
 const artists=[{id:'a',agency:['A','B']},{id:'b',agency:['A','B']},{id:'c',agency:['A','C']},{id:'d',agency:['D']},{id:'s',artistType:'solo',agency:['D']}];
 const get=a=>a.agency||[], counts=agencyGroupCounts(artists,get);
 assert.equal(counts.get('A'),3);assert.equal(counts.get('D'),1);
 const rows=[{agency:['A']},{agency:['B']},{agency:['C','D']},{agency:[]}];
 const m=matrixCells(rows,'agency','agency',counts);
 assert.deepEqual(m.xs,['A','B','기타','미확인']);assert.deepEqual(m.ys,m.xs);assert.equal(m.groups.get(JSON.stringify(['기타','기타'])).length,1);
 const byId=new Map(artists.map(a=>[a.id,a]));
 assert.deepEqual(personMatrixAgency({memberships:[{groupId:'a',status:'current'},{groupId:'d',status:'former'}]},byId,get),['A','B']);
 assert.deepEqual(personMatrixAgency({agency:['C'],memberships:[{groupId:'a',status:'current'}]},byId,get),['C']);
});

test('all heatmap periods use newest left, highest total top, and KST boundaries',()=>{
 const d={asOf:'2026-12-06T16:00:00Z',artists:[{artistId:'a',series:[{date:'2026-12-07',observedUploads:3},{date:'2026-12-06',observedUploads:2}]},{artistId:'b',series:[{date:'2026-12-07',observedUploads:8}]}]};
 const artists=[{id:'a',name:'A'},{id:'b',name:'B'}];
 for(const [bucket,starts] of [['day',['2026-12-07','2026-12-06']],['week',['2026-12-07','2026-11-30']],['month',['2026-12-01','2026-11-01']]]){
  const result=heatmapRows(d,artists,2,'observedUploads',bucket);
  assert.deepEqual(result.weeks,starts);
  assert.deepEqual(result.rows.map(r=>r.id),['b','a']);
  assert.deepEqual(result.rows[0].bins,[8,null]);
  assert.deepEqual(result.rows[1].bins,bucket==='month'?[5,null]:[3,2]);
 }
});
