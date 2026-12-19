import {dedupe, isShortContent, monthKey} from './lib.js';
import {PROGRAM_RELATIONS} from './program-relations.js';
const hasHttps=value=>typeof value==='string'&&value.startsWith('https://');

export function buildArtistRelationIndex(groups,people=[]){
 const nodes=new Map(),edges=new Map(),adjacency=new Map();
 const addNode=node=>{nodes.set(node.key,node);if(!adjacency.has(node.key))adjacency.set(node.key,[]);};
 const addEdge=(a,b,label,type='lineage',details={})=>{
  if(!nodes.has(a)||!nodes.has(b)||a===b)return;
  const key=[a,b].sort().join('|')+'|'+type+'|'+label;
  if(edges.has(key))return;
  const edge={id:key,from:a,to:b,label,type,...details};edges.set(key,edge);
  adjacency.get(a).push(edge);adjacency.get(b).push(edge);
 };
 for(const group of groups)addNode({key:'group:'+group.id,id:group.id,name:group.name,nameKo:group.nameKo,kind:'group',artist:group});
 const groupIds=new Set(groups.map(g=>g.id));
 const contextBuckets=new Map();
 const normalizeContext=value=>String(value||'').normalize('NFKC').toLocaleLowerCase().replace(/[\s·._()\-]/g,'');
 const addContextEvidence=(person,type,value,label,edgeLabel,sourceUrl,period={})=>{
  const normalized=normalizeContext(value);if(!normalized)return;
  const key=type+':'+normalized;
  if(!contextBuckets.has(key))contextBuckets.set(key,{key,type,value,label,people:new Map(),sources:new Set()});
  const bucket=contextBuckets.get(key);
  bucket.people.set(person.id+'|'+edgeLabel,{personId:person.id,label:edgeLabel,sourceUrl,...period});
  if(hasHttps(sourceUrl))contextBuckets.get(key).sources.add(sourceUrl);
 };
 for(const group of groups){
  for(const id of [...group.previousGroupIds||[],...group.relatedGroupIds||[]]){
   if(!groupIds.has(id))continue;
   const previous=group.previousGroupIds?.includes(id);
   addEdge('group:'+group.id,'group:'+id,previous?'이전 그룹·재결성':'연결된 그룹','lineage',{sourceUrl:group.careerEvidence?.find(hasHttps)});
  }
 }
 for(const person of people){
  const memberships=[...new Map((person.memberships||[]).filter(m=>groupIds.has(m.groupId)).map(m=>[m.groupId,m])).values()];
  const soloIds=(person.soloIds||[]).filter(id=>groupIds.has(id));
  const linkedIds=[...new Set([...memberships.map(m=>m.groupId),...soloIds])];
  if(!linkedIds.length)continue;
  const key='person:'+person.id;
  addNode({key,id:person.id,name:person.nameKo||person.name,kind:'person',person,groupIds:linkedIds});
  for(const membership of memberships){
   const status=membership.status==='former'?'전 멤버':membership.status==='linked'?'연결 활동':'멤버';
   addEdge('group:'+membership.groupId,key,status,'membership',{sourceUrl:membership.sourceUrl,startDate:membership.joinedAt,endDate:membership.leftAt});
  }
  for(const soloId of soloIds)addEdge(key,'group:'+soloId,'솔로 활동','solo');
  for(const row of person.agencyHistory||[]){
   if(!row.name||!hasHttps(row.sourceUrl)||!['current','former'].includes(row.status)||!['agency','label',undefined].includes(row.role))continue;
   addContextEvidence(person,'agency',row.name,'소속사 · '+row.name,row.status==='former'?'전 소속사':'현 소속사',row.sourceUrl,{startDate:row.startDate,endDate:row.endDate});
  }
  for(const row of person.educationHistory||[]){
   if(!row.schoolName||!(row.evidenceUrls||[]).some(hasHttps))continue;
   addContextEvidence(person,'school',row.schoolName,'학교 · '+row.schoolName,'동일 학교',(row.evidenceUrls||[]).find(hasHttps),{startDate:row.attendanceStart,endDate:row.attendanceEnd});
  }
  for(const row of person.programHistory||[]){
   if(!row.programName||!hasHttps(row.sourceUrl))continue;
   const key=row.programId||row.programName;
   const role={mc:'MC',fixed:'고정 출연',panel:'패널',recurring:'반복 게스트',guest:'게스트'}[row.role]||'공동 출연';
   addContextEvidence(person,'program',key,'콘텐츠 · '+row.programName,role,row.sourceUrl,{startDate:row.startDate,endDate:row.endDate});
  }
  const birthplace=person.birthPlace,placeSource=person.profileSources?.birthPlace?.sourceUrl;
  if(birthplace&&hasHttps(placeSource)&&String(birthplace).trim().length>=4)
   addContextEvidence(person,'region',birthplace,'출신 지역 · '+birthplace,'동일 출신 지역',placeSource);
 }
 const programBuckets=new Map();
 const peopleById=new Map(people.map(person=>[person.id,person]));
 const normalizePersonName=value=>String(value||'').normalize('NFKC').toLocaleLowerCase().replace(/[\s·._()\-]/g,'');
 for(const program of PROGRAM_RELATIONS){
  const key='program:'+program.id,participants=new Map();
  for(const entry of program.participants||[]){
   const wanted=normalizePersonName(entry.name);
   const matches=entry.personIds?[]:people.filter(person=>[person.name,person.nameKo,...person.aliases||[]].some(name=>normalizePersonName(name)===wanted));
   const person=entry.personIds?entry.personIds.map(id=>peopleById.get(id)).find(candidate=>candidate&&nodes.has('person:'+candidate.id)):matches.length===1?matches[0]:null;
   const sourceUrl=entry.sourceUrl||program.sourceUrl;
   const personKey=person&&nodes.has('person:'+person.id)?'person:'+person.id:null;
   if(personKey)participants.set(personKey,{...entry,sourceUrl});
   else if(entry.personIds&&program.confidence==='official'&&hasHttps(sourceUrl)){
    const castKey=key+':'+wanted;
    addNode({key:castKey,id:castKey,name:entry.name,kind:'person',sourceUrl});
    participants.set(castKey,{...entry,sourceUrl});
   }
  }
  if(participants.size>=2)programBuckets.set(key,{key,name:'콘텐츠 · '+program.name+(program.confidence==='reported'?' · 2차 자료':''),participants,sourceUrl:program.sourceUrl||program.participants.find(p=>p.sourceUrl)?.sourceUrl,confidence:program.confidence});
 }
 for(const bucket of programBuckets.values()){
  addNode({key:bucket.key,id:bucket.key,name:bucket.name,kind:'context',contextType:'program',sourceUrl:bucket.sourceUrl,confidence:bucket.confidence});
  for(const [personKey,row] of bucket.participants)addEdge(personKey,bucket.key,row.role||'공동 출연','program',{sourceUrl:row.sourceUrl,startDate:row.startDate,endDate:row.endDate});
 }
 for(const bucket of contextBuckets.values()){
  if(new Set([...bucket.people.values()].map(row=>row.personId)).size<2)continue;
  addNode({key:bucket.key,id:bucket.key,name:bucket.label,kind:'context',contextType:bucket.type,sourceUrls:[...bucket.sources],sourceUrl:[...bucket.sources][0]||null});
  for(const {personId,label,...details} of bucket.people.values())addEdge('person:'+personId,bucket.key,label,bucket.type,details);
 }
 return {nodes,edges:[...edges.values()],adjacency};
}

export function expandArtistRelations(index,id,depth=2){
 const start='group:'+id;if(!index.nodes.has(start))return {nodes:[],edges:[]};
 const distance=new Map([[start,0]]),queue=[start];
 while(queue.length){
  const key=queue.shift(),d=distance.get(key);if(d>=depth)continue;
  for(const edge of index.adjacency.get(key)||[]){
   const other=edge.from===key?edge.to:edge.from;
   if(!distance.has(other)){distance.set(other,d+1);queue.push(other);}
  }
 }
 const nodes=[...distance].map(([key,d])=>({...index.nodes.get(key),distance:d,degree:(index.adjacency.get(key)||[]).length}));
 const visible=new Set(distance.keys());
 const edges=index.edges.filter(edge=>visible.has(edge.from)&&visible.has(edge.to));
 return {nodes,edges};
}

export function artistRelations(groups,id){
 const current=groups.find(group=>group.id===id);
 if(!current)return [];
 return groups.filter(group=>group.id!==id).flatMap(artist=>{
  let label=null;
  if(current.previousGroupIds?.includes(artist.id))label='이전 소속 그룹';
  else if(current.relatedGroupIds?.includes(artist.id))label='연결된 그룹';
  else if(artist.previousGroupIds?.includes(id))label='이 그룹 출신';
  else if(artist.relatedGroupIds?.includes(id))label='연결된 솔로 활동';
  return label?[{artist,label}]:[];
 });
}

export const comparisonMetrics=[
 ['total','전체 영상'],['music','MUSIC'],['own','자체 콘텐츠'],
 ['external','외부 콘텐츠'],['live','라이브'],['shorts','쇼츠'],
];
const rollingWindow=90*86400000;

export function compareArtistContent(rows, ids, {recent=false,year='',month='',now=Date.now()}={}){
 const totals=ids.map(()=>Object.fromEntries(comparisonMetrics.map(([key])=>[key,0])));
 const monthly=new Map();
 const shared=[];
 const start=now-rollingWindow;
 const videos=dedupe(rows).sort((a,b)=>Date.parse(b.publishedAt)-Date.parse(a.publishedAt));
 for(const video of videos){
  const timestamp=Date.parse(video.publishedAt);
  if(video.demo||!Number.isFinite(timestamp)||(recent&&(timestamp<start||timestamp>now)))continue;
  const period=monthKey(timestamp);
  if((year&&period.slice(0,4)!==year)||(month&&period.slice(5,7)!==month))continue;
  const matches=ids.map(id=>video.groupIds.includes(id));
  if(!matches.some(Boolean))continue;
  if(matches.every(Boolean))shared.push(video);
  const counts=monthly.get(period)||ids.map(()=>0);
  const hasType=type=>video.category===type||video.contentTypes?.includes(type);
  matches.forEach((matchesArtist,index)=>{
   if(!matchesArtist)return;
   const total=totals[index];
   counts[index]++;
   total.total++;
   if(hasType('music'))total.music++;
   if(hasType('own'))total.own++;
   if(hasType('external'))total.external++;
   if(video.format==='live')total.live++;
   if(isShortContent(video))total.shorts++;
  });
  monthly.set(period,counts);
 }
 const first=recent?monthKey(start):year?(month?year+'-'+month:year+'-01'):'';
 const last=recent?monthKey(now):year?(month?year+'-'+month:year+'-12'):'';
 if(first){
  const cursor=new Date(first+'-01T00:00:00Z');
  for(let period=first;period<=last;period=cursor.toISOString().slice(0,7)){
   if(!monthly.has(period))monthly.set(period,ids.map(()=>0));
   cursor.setUTCMonth(cursor.getUTCMonth()+1);
  }
 }
 const months=[...monthly].sort(([a],[b])=>a.localeCompare(b)).map(([month,counts])=>({month,counts}));
 return {totals,months,shared};
}
