import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {networkNeighborhood,layoutCompanyNetwork,companyArtistCounts,companyDebutGroupCounts,RELATION_TYPES} from '../src/company-network.js';
const data=JSON.parse(fs.readFileSync(new URL('../src/company-network-data.json',import.meta.url),'utf8'));
test('company traversal includes exactly four hops from either end',()=>{
 const companies=Array.from({length:6},(_,id)=>({id:String(id),name:String(id)}));
 const relations=companies.slice(1).map(({id},i)=>({from:String(i),to:id,type:'control',status:'current'}));
 assert.deepEqual(networkNeighborhood({companies,relations},'0',{depth:4}).nodes.map(n=>n.id),['0','1','2','3','4']);
 assert.deepEqual(networkNeighborhood({companies,relations},'5',{depth:4}).nodes.map(n=>n.id),['5','4','3','2','1']);
});
test('all seed links have known nodes, unique IDs, relation types and sources',()=>{
 const ids=new Set(data.companies.map(c=>c.id));
 assert.equal(ids.size,data.companies.length);
 assert.equal(new Set(data.relations.map(e=>e.id)).size,data.relations.length);
 for(const e of data.relations){assert.ok(ids.has(e.from)&&ids.has(e.to));assert.ok(RELATION_TYPES[e.type]);assert.match(e.sourceUrl,/^https:\/\//);}
});
test('clicking a neighbor produces a new centered graph and its direct relations',()=>{
 const before=networkNeighborhood(data,'jyp',{depth:1});
 assert.ok(before.nodes.some(n=>n.id==='cube'&&n.distance===1));
 const after=networkNeighborhood(data,'cube',{depth:1});
 assert.ok(after.nodes.some(n=>n.id==='s2'&&n.distance===1));
 assert.ok(after.nodes.some(n=>n.id==='cube'&&n.distance===0));
 const layout=layoutCompanyNetwork(after,'cube');
 assert.deepEqual(layout.positions.get('cube'),{x:layout.width/2,y:layout.height/2});
});
test('announced and abandoned acquisitions never become confirmed control',()=>{
 const current=networkNeighborhood(data,'sm',{depth:3,history:false});
 assert.ok(!current.edges.some(e=>e.status==='announced'||e.type==='attempt'));
 const past=networkNeighborhood(data,'cube',{depth:1,year:2011});
 assert.ok(!past.edges.some(e=>e.year>2011));
});
test('artist counts use current source-linked direct agency only',()=>{
 const companies=[{id:'jyp',name:'JYP',aliases:['JYP Entertainment']}];
 const base={name:'JYP Entertainment',sourceUrl:'https://example.com',status:'current'};
 const counts=companyArtistCounts(companies,[{id:'a',agencyHistory:[base,base]},{id:'b',agencyHistory:[{...base,role:'label'}]},{id:'c',agencyHistory:[{...base,status:'former'}]}]);
 assert.equal(counts.get('jyp').size,1);
});

test('only four core relationship types plus optional cooperation remain',()=>{
 assert.ok(!data.companies.some(c=>c.id==='yedang'));
 assert.ok(!data.relations.some(e=>e.type==='attempt'||e.from==='yedang'||e.to==='yedang'));
 for(const type of ['control','acquisition','founder','investment','cooperation'])assert.ok(data.relations.some(e=>e.type===type));
});
test('debut-group counts use source-backed agency active at debut',()=>{
 const companies=[{id:'old',name:'Old Co',aliases:[]},{id:'new',name:'New Co',aliases:[]}];
 const groups=[
  {id:'a',debutDate:'2018-05-01',agencyHistory:[
   {name:'Old Co',role:'agency',status:'former',startDate:'2017-01-01',endDate:'2020-01-01',sourceUrl:'https://example.com/a'},
   {name:'New Co',role:'agency',status:'current',startDate:'2021-01-01',sourceUrl:'https://example.com/b'}]},
  {id:'b',debutYear:2019,agencyHistory:[{name:'New Co',role:'agency',status:'current',sourceUrl:'https://example.com/c'}]},
  {id:'c',debutYear:2020,agencyHistory:[{name:'Unknown',role:'agency',status:'current',sourceUrl:'https://example.com/d'}]}
 ];
 const counts=companyDebutGroupCounts(companies,groups);
 assert.equal(counts.get('old'),1);
 assert.equal(counts.get('new'),1);
});

test('company network UI renders centered graph and accessible recenter controls',async()=>{
 const {createServer}=await import('vite'),React=await import('react'),{renderToStaticMarkup}=await import('react-dom/server');
 const server=await createServer({optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false,ws:false,watch:null}});
 try{
  const {default:CompanyNetwork}=await server.ssrLoadModule('/src/CompanyNetwork.jsx');
  const html=renderToStaticMarkup(React.createElement(CompanyNetwork,{catalog:{groups:[]}}));
  assert.match(html,/엔터테인먼트 산업 관계망/);
  assert.match(html,/aria-label="HYBE 중심으로 이동 · 드래그하여 이동"[^>]*aria-pressed="true"/);
  assert.match(html,/aria-label="BIGHIT MUSIC 중심으로 이동 · 드래그하여 이동"/);
  assert.match(html,/회사 연결 네트워크/);
 }finally{await server.close();}
});
