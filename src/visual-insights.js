// Observed data only; missing dates do not establish inactivity.
export const CONTENT_TYPES=['music','broadcast','radio','officialContent','externalConfirmed','live','shorts'];
const DAY=86400000;
export function heatmapRows(data,artists,count=12,metric='observedUploads',bucket='week'){
 const stamp=Date.parse(data?.asOf);if(!Number.isFinite(stamp))return {weeks:[],ends:[],rows:[]};
 const last=new Date(stamp+9*3600000);last.setUTCHours(0,0,0,0);
 const today=last.getTime(),monday=today-((last.getUTCDay()+6)%7)*DAY;
 const starts=Array.from({length:count},(_,i)=>bucket==='month'?Date.UTC(last.getUTCFullYear(),last.getUTCMonth()-i,1):bucket==='day'?today-i*DAY:monday-i*7*DAY);
 const ends=starts.map(s=>Math.min(today+DAY,bucket==='month'?Date.UTC(new Date(s).getUTCFullYear(),new Date(s).getUTCMonth()+1,1):s+(bucket==='day'?DAY:7*DAY)));
 const iso=s=>new Date(s).toISOString().slice(0,10);
 const known=new Map((data.artists||[]).map(r=>[r.artistId,r]));
 return {weeks:starts.map(iso),ends:ends.map(iso),rows:artists.map(a=>{
  const r=known.get(a.id),series=r?.series||[];
  const bins=starts.map((s,i)=>{const values=series.filter(d=>{const t=Date.parse(d.date);return t>=s&&t<ends[i];});
   const n=values.reduce((sum,d)=>sum+(Number.isFinite(d[metric])?d[metric]:0),0);
   const covered=metric==='official'&&Object.entries(r?.windows||{}).some(([days,w])=>w.officialCoverage==='complete'&&s>=stamp+9*3600000-Number(days)*DAY);
   return n>0?n:covered?0:null;
  });return {id:a.id,name:a.name,bins,total:bins.reduce((n,v)=>n+(v||0),0)};
 }).sort((a,b)=>b.total-a.total||a.name.localeCompare(b.name))};
}
export function contentPoints(data,artists,days=90,min=10){
 const lookup=new Map((data?.artists||[]).map(r=>[r.artistId,r]));
 return artists.flatMap(a=>{const types=lookup.get(a.id)?.windows?.[String(days)]?.types;if(!types)return [];
  const raw=CONTENT_TYPES.map(k=>Math.max(0,Number(types[k])||0)),n=raw.reduce((s,v)=>s+v,0),counts=raw.map((v,i)=>CONTENT_TYPES[i]==='shorts'?v*0.1:v),weighted=counts.reduce((s,v)=>s+v,0);
  return n>=min?[{id:a.id,name:a.name,n,shares:counts.map(v=>v/weighted)}]:[];
 });
}
const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
export function contentPca(points){
 if(points.length<3)return {points:[],variance:[0,0]};
 const k=CONTENT_TYPES.length,mean=Array.from({length:k},(_,i)=>points.reduce((s,p)=>s+p.shares[i],0)/points.length);
 const centered=points.map(p=>p.shares.map((v,i)=>v-mean[i]));
 const cov=Array.from({length:k},(_,i)=>Array.from({length:k},(_,j)=>centered.reduce((s,v)=>s+v[i]*v[j],0)/(points.length-1)));
 const trace=cov.reduce((s,r,i)=>s+r[i],0);
 if(trace<1e-12)return {points:[],variance:[0,0]};
 const axes=[],eigen=[];
 for(let axis=0;axis<2;axis++){
  const orth=v=>axes.reduce((a,b)=>{const d=dot(a,b);return a.map((x,i)=>x-d*b[i]);},v);
  let best=null,bestValue=-1;
  for(let seed=0;seed<k;seed++){
   let v=orth(Array.from({length:k},(_,i)=>Number(i===seed)));
   for(let iter=0;iter<80;iter++){const w=orth(cov.map(r=>dot(r,v))),norm=Math.sqrt(dot(w,w));if(norm<1e-12){v=Array(k).fill(0);break;}v=w.map(x=>x/norm);}
   const value=dot(v,cov.map(r=>dot(r,v)));if(value>bestValue){best=v;bestValue=value;}
  }
  axes.push(best);eigen.push(Math.max(0,bestValue));
 }
 return {points:points.map((p,i)=>({...p,x:dot(centered[i],axes[0]),y:dot(centered[i],axes[1])})),variance:eigen.map(v=>v/trace)};
}
export const UNKNOWN='미확인', OTHER='기타';
export function matrixYear(value,asOf){
 const s=String(value??'').trim(),max=Number(String(asOf||new Date().toISOString()).slice(0,4));
 if(!/^\d{4}(?:-\d{2}){0,2}$/.test(s))return null;
 const y=Number(s.slice(0,4));
 return y>=1900&&y<=max?s.slice(0,4):null;
}
const distinctValues=value=>[...new Set((Array.isArray(value)?value:[value]).filter(v=>v!=null&&String(v).trim()&&v!==UNKNOWN).map(v=>String(v).trim()))];
// Count distinct registered groups, not their members or solo artists.
export function agencyGroupCounts(artists,agencyFor){
 const counts=new Map(),seen=new Set();
 for(const a of artists){
  if(a.artistType==='solo'||seen.has(a.id))continue;
  seen.add(a.id);
  for(const agency of distinctValues(agencyFor(a)))counts.set(agency,(counts.get(agency)||0)+1);
 }
 return counts;
}
export function personMatrixAgency(person,artistsById,agencyFor){
 const direct=distinctValues(agencyFor(person));
 if(direct.length)return direct;
 const solo=distinctValues((person.soloArtists||[]).flatMap(agencyFor));
 if(solo.length)return solo;
 // Group affiliation is a reference, not proof of a personal contract.
 return distinctValues((person.memberships||[]).filter(h=>h.status==='current').map(h=>artistsById.get(h.groupId)).filter(Boolean).flatMap(agencyFor));
}
export function matrixCells(rows,xKey,yKey,agencyCounts=new Map()){
 const groups=new Map(),xs=new Set(),ys=new Set();
 const values=(row,key)=>{
  const list=distinctValues(row[key]);
  if(!list.length)return [UNKNOWN];
  return key==='agency'?[...new Set(list.map(a=>(agencyCounts.get(a)||0)<2?OTHER:a))]:list;
 };
 for(const row of rows){
  const xv=values(row,xKey),yv=values(row,yKey);
  for(const x of xv)for(const y of yv){
   if(xKey===yKey&&x!==y)continue;
   xs.add(x);ys.add(y);const key=JSON.stringify([x,y]);
   if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);
  }
 }
 const rank=(v,key)=>v===UNKNOWN?2:key==='agency'&&v===OTHER?1:0;
 const sort=key=>(a,b)=>{
  const special=rank(a,key)-rank(b,key);if(special)return special;
  if(key==='birth'||key==='debut')return Number(b)-Number(a);
  if(key==='agency')return (agencyCounts.get(b)||0)-(agencyCounts.get(a)||0)||a.localeCompare(b,'ko',{numeric:true});
  return a.localeCompare(b,'ko',{numeric:true});
 };
 return {xs:[...xs].sort(sort(xKey)),ys:[...ys].sort(sort(yKey)),groups};
}
// Recursive area partition: each leaf's area is proportional to its count.
export function treemap(items,x=0,y=0,w=800,h=450){
 if(!items.length)return [];
 if(items.length===1)return [{...items[0],x,y,w,h}];
 const sum=items.reduce((s,a)=>s+a.items.length,0);let cut=1,part=items[0].items.length;
 while(cut<items.length-1&&part+items[cut].items.length/2<sum/2){part+=items[cut].items.length;cut++;}
 const ratio=part/sum;
 return w>=h?[...treemap(items.slice(0,cut),x,y,w*ratio,h),...treemap(items.slice(cut),x+w*ratio,y,w*(1-ratio),h)]:[...treemap(items.slice(0,cut),x,y,w,h*ratio),...treemap(items.slice(cut),x,y+h*ratio,w,h*(1-ratio))];
}
