// Company graph uses explicit source-backed edges, never artist co-occurrence as ownership.
export const RELATION_TYPES={
 control:{label:'계열·지배구조',color:'#518ec2',weight:90},
 acquisition:{label:'인수·합병',color:'#48a795',weight:95},
 founder:{label:'인적 계보·독립 창업',color:'#e4a153',weight:70},
 investment:{label:'지분 투자',color:'#a486cf',weight:60},
 cooperation:{label:'사업·제작 협력',color:'#c886a5',weight:35}
};
export const STATUS_LABEL={current:'현재 공식 확인',reported:'해당 시점 확인',historical:'역사적 관계',announced:'발표·완료 미확인'};
export function networkNeighborhood(data,center,{depth=2,types=Object.keys(RELATION_TYPES),history=true,year=2026,minWeight=0}={}){
 const byId=new Map(data.companies.map(c=>[c.id,c])),eligible=data.relations.filter(e=>byId.has(e.from)&&byId.has(e.to)&&types.includes(e.type)&&(e.weight??RELATION_TYPES[e.type]?.weight??0)>=minWeight&&(!e.year||e.year<=year)&&(history||(e.status==='current'||e.status==='reported')&&(!e.endYear||year<e.endYear)));
 const distance=new Map();if(byId.has(center))distance.set(center,0);
 for(let d=0;d<depth;d++){for(const e of eligible){if(distance.get(e.from)===d&&!distance.has(e.to))distance.set(e.to,d+1);if(distance.get(e.to)===d&&!distance.has(e.from))distance.set(e.from,d+1);}}
 const edges=eligible.filter(e=>distance.has(e.from)&&distance.has(e.to));
 const nodes=[...distance].map(([id,d])=>({...byId.get(id),distance:d,degree:edges.filter(e=>e.from===id||e.to===id).length}));
 return {nodes,edges};
}
export function layoutCompanyNetwork(graph,center){
 const rings=new Map();for(const n of graph.nodes){if(!rings.has(n.distance))rings.set(n.distance,[]);rings.get(n.distance).push(n);}
 const maxRadius=Math.max(180,...[...rings].filter(([d])=>d>0).map(([d,ns])=>Math.max(d*160,ns.length*112/(2*Math.PI))));
 const width=Math.max(680,Math.ceil(2*maxRadius+180)),height=width,cx=width/2,cy=height/2;
 const positions=new Map();positions.set(center,{x:cx,y:cy});
 for(const [d,ns] of rings){if(!d)continue;const radius=Math.min(maxRadius,Math.max(d*160,ns.length*112/(2*Math.PI)));ns.sort((a,b)=>b.degree-a.degree||(b.debutGroupCount||0)-(a.debutGroupCount||0)||a.name.localeCompare(b.name));ns.forEach((n,i)=>{const theta=-Math.PI/2+2*Math.PI*(i+(d%2?0:.5))/ns.length;positions.set(n.id,{x:cx+radius*Math.cos(theta),y:cy+radius*Math.sin(theta)});});}
 return {width,height,positions};
}
export function normalizeCompanyName(s){return String(s||'').normalize('NFKC').toLowerCase().replace(/[\s.·_()\-]/g,'').replace(/엔터테인먼트|entertainment/g,'');}
export function companyArtistCounts(companies,artists){
 const aliases=new Map();for(const c of companies)for(const n of [c.name,...c.aliases||[]]){const key=normalizeCompanyName(n);if(key)aliases.set(key,c.id);}
 const byCompany=new Map();for(const a of artists){for(const h of [...a.agencyHistory||[],...a.personProfile?.agencyHistory||[]]){if(h.status!=='current'||(h.role||'agency')!=='agency'||!/^https:\/\//.test(h.sourceUrl||''))continue;const id=aliases.get(normalizeCompanyName(h.name));if(!id)continue;if(!byCompany.has(id))byCompany.set(id,new Map());byCompany.get(id).set(a.id,a);}}
 return byCompany;
}

export function companyDebutGroupCounts(companies,groups){
 const aliases=new Map();for(const company of companies)for(const name of [company.name,...company.aliases||[]]){const key=normalizeCompanyName(name);if(key)aliases.set(key,company.id);}
 const counts=new Map();
 for(const group of groups){
  if(group.artistType==='solo')continue;
  const debutDate=String(group.debutDate||group.debutYear||'').slice(0,10);
  if(!/^\d{4}/.test(debutDate))continue;
  const history=[...(group.agencyHistory||[]),...(group.personProfile?.agencyHistory||[])].filter(row=>
   ['agency','label'].includes(row.role||'agency')&&/^https:\/\//.test(row.sourceUrl||'')&&['current','former'].includes(row.status));
  const debutCompanies=new Set();
  for(const row of history){
   const start=String(row.startDate||'').slice(0,10),end=String(row.endDate||'').slice(0,10);
   if(start&&start>debutDate)continue;
   if(end&&end<debutDate)continue;
   if(!start&&!end&&history.length>1)continue;
   const id=aliases.get(normalizeCompanyName(row.name));
   if(id)debutCompanies.add(id);
  }
  for(const id of debutCompanies)counts.set(id,(counts.get(id)||0)+1);
 }
 return counts;
}
