import test from 'node:test';
import assert from 'node:assert/strict';
import {artistRelations, buildArtistRelationIndex, expandArtistRelations, compareArtistContent} from '../src/artist-comparison.js';

test('ENA cast uses canonical IDs and keeps program-only cast independent',()=>{
 const groups=[{id:'a',name:'A'},{id:'b',name:'B'}];
 const people=[
  {id:'person-fc40e5ea793fc7ac',name:'혜리',memberships:[{groupId:'a'}]},
  {id:'other-hyeri',name:'혜리',memberships:[{groupId:'b'}]},
  {id:'lsf-chaewon',name:'김채원',memberships:[{groupId:'b'}]},
  {id:'person-a669d6c62ed7fcb9',name:'김채원',memberships:[{groupId:'b'}]},
 ];
 const index=buildArtistRelationIndex(groups,people);
 const graph=expandArtistRelations(index,'a',4);
 const program='program:hyemiriyechaepa';
 const cast=index.edges.filter(e=>e.to===program);
 assert.equal(cast.length,6);
 assert.ok(cast.every(e=>e.label==='고정 출연'&&e.sourceUrl.startsWith('https://ktena.co.kr/')));
 assert.ok(!cast.some(e=>e.from==='person:other-hyeri'||e.from==='person:person-a669d6c62ed7fcb9'));
 assert.equal(graph.nodes.find(node=>node.key==='group:b').distance,4);
 assert.equal(expandArtistRelations(index,'b',4).nodes.find(node=>node.key==='group:a').distance,4);
});

test('relationships can be followed in both directions and retain their meaning', () => {
 const old={id:'old'}, solo={id:'solo',previousGroupIds:['old','missing','old'],relatedGroupIds:['old','current']}, current={id:'current'};
 const groups=[old,solo,current];
 assert.deepEqual(artistRelations(groups,'old'),[{artist:solo,label:'이 그룹 출신'}]);
 assert.deepEqual(artistRelations(groups,'solo'),[{artist:old,label:'이전 소속 그룹'},{artist:current,label:'연결된 그룹'}]);
 assert.deepEqual(artistRelations(groups,'current'),[{artist:solo,label:'연결된 솔로 활동'}]);
});

test('multi-hop graph expands symmetrically through text-only member nodes',()=>{
 const groups=[
  {id:'old',name:'OLD'},
  {id:'solo',name:'SOLO',artistType:'solo',relatedMemberIds:['p']},
  {id:'current',name:'CURRENT',relatedGroupIds:['solo']}
 ];
 const people=[{id:'p',name:'Person',memberships:[{groupId:'old',status:'former'}],soloIds:['solo']}];
 const index=buildArtistRelationIndex(groups,people);
 const one=expandArtistRelations(index,'old',1);
 const two=expandArtistRelations(index,'old',2);
 assert(one.nodes.some(n=>n.kind==='person'&&n.id==='p'));
 assert(!one.nodes.some(n=>n.kind==='group'&&n.id==='solo'));
 assert(two.nodes.some(n=>n.kind==='group'&&n.id==='solo'));
 assert(two.nodes.some(n=>n.kind==='person'&&n.id==='p'));
 const reverse=expandArtistRelations(index,'solo',2);
 assert(reverse.nodes.some(n=>n.kind==='group'&&n.id==='old'));
 assert(reverse.nodes.some(n=>n.kind==='group'&&n.id==='current'));
 assert(two.edges.some(e=>e.type==='membership'));
});

test('shared agency, school, region and program context require source evidence',()=>{
 const groups=[{id:'a',name:'A'},{id:'b',name:'B'}];
 const people=[
  {id:'p1',name:'P1',memberships:[{groupId:'a',status:'current'}],
   agencyHistory:[{name:'Agency X',status:'current',role:'agency',sourceUrl:'https://example.com/a'}],
   educationHistory:[{schoolName:'School X',evidenceUrls:['https://example.com/s']}],
   birthPlace:'서울특별시 강남구',profileSources:{birthPlace:{sourceUrl:'https://example.com/p'}},
   programHistory:[{programId:'show-x',programName:'Show X',role:'mc',sourceUrl:'https://example.com/show'}]},
  {id:'p2',name:'P2',memberships:[{groupId:'b',status:'former'}],
   agencyHistory:[{name:'Agency X',status:'former',role:'agency',sourceUrl:'https://example.com/b'}],
   educationHistory:[{schoolName:'School X',evidenceUrls:['https://example.com/t']}],
   birthPlace:'서울특별시 강남구',profileSources:{birthPlace:{sourceUrl:'https://example.com/q'}},
   programHistory:[{programId:'show-x',programName:'Show X',role:'mc',sourceUrl:'https://example.com/show2'}]}
 ];
 const index=buildArtistRelationIndex(groups,people);
 const graph=expandArtistRelations(index,'a',4);
 for(const type of ['agency','school','region','program'])assert.ok(graph.edges.some(e=>e.type===type));
 assert.ok(graph.nodes.some(n=>n.kind==='context'&&n.name==='학교 · School X'));
});

test('official recurring show casts connect only uniquely resolved artist identities',()=>{
 const groups=[{id:'g',name:'G'}];
 const people=[
  {id:'bibi',name:'비비',memberships:[{groupId:'g',status:'current'}]},
  {id:'yena',name:'최예나',memberships:[{groupId:'g',status:'current'}]},
  {id:'shuhua',name:'슈화',memberships:[{groupId:'g',status:'current'}]},
  {id:'haewon',name:'해원',memberships:[{groupId:'g',status:'current'}]},
  {id:'tsuki',name:'츠키',memberships:[{groupId:'g',status:'current'}]},
  {id:'jiwon',name:'박지원',memberships:[{groupId:'g',status:'current'}]}
 ];
 const index=buildArtistRelationIndex(groups,people);
 const graph=expandArtistRelations(index,'g',3);
 assert.ok(graph.nodes.some(n=>n.kind==='context'&&n.name==='콘텐츠 · 여고추리반'));
 assert.ok(graph.nodes.some(n=>n.kind==='context'&&n.name==='콘텐츠 · 워크돌'));
 assert.ok(graph.edges.some(e=>e.type==='program'&&e.label==='MC'));
});

test('comparison deduplicates shared videos and counts overlapping types in KST', () => {
 const shared={id:'shared',publishedAt:'2026-01-31T15:00:00Z',groupIds:['a','b'],category:'music',format:'short',contentTypes:['own','external']};
 const older={...shared,id:'older',publishedAt:'2026-01-31T14:59:59Z',groupIds:['a']};
 const demo={...shared,id:'demo',demo:true};
 const result=compareArtistContent([shared,shared,older,demo],['a','b'],{year:'2026',month:'02'});
 assert.deepEqual(result.totals,[{total:1,music:1,own:1,external:1,live:0,shorts:1},{total:1,music:1,own:1,external:1,live:0,shorts:1}]);
 assert.deepEqual(result.months,[{month:'2026-02',counts:[1,1]}]);
 assert.deepEqual(result.shared,[shared]);
});

test('comparison includes the start of the rolling window and excludes future items', () => {
 const row=(id,publishedAt)=>({id,publishedAt,groupIds:['a']});
 const result=compareArtistContent([
  row('start','2026-01-01T00:00:00Z'),
  row('before','2025-12-31T23:59:59Z'),
  row('future','2026-04-01T00:00:01Z'),
 ],['a','b'],{recent:true,now:Date.parse('2026-04-01T00:00:00Z')});
 assert.equal(result.totals[0].total,1);
 assert.deepEqual(result.months.map(entry=>entry.counts),[[1,0],[0,0],[0,0],[0,0]]);
});
