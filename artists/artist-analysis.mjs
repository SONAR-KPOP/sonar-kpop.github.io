export function fullAge(birth, at) {
  const valid = v => /^\d{4}-\d{2}-\d{2}$/.test(v || '') && new Date(v).toISOString().slice(0, 10) === v;
  if (!valid(birth) || !valid(at) || birth > at) return null;
  return +at.slice(0,4) - +birth.slice(0,4) - (at.slice(5) < birth.slice(5) ? 1 : 0);
}
export function ageSummary(values) {
  const a=values.filter(Number.isFinite).sort((x,y)=>x-y), n=a.length;
  if(!n)return {count:0,mean:null,median:null,min:null,max:null};
  const mean=a.reduce((x,y)=>x+y,0)/n, r=x=>Math.round(x*100)/100;
  return {count:n,mean:r(mean),median:r(n%2?a[(n-1)/2]:(a[n/2-1]+a[n/2])/2),min:a[0],max:a[n-1]};
}
function histories(member){return member.membershipHistory?.length?member.membershipHistory:[{groupId:member.groupId,status:member.status||'current'}]}
export function analyzeArtists(catalog={}, today=new Date().toISOString().slice(0,10)) {
  const artists=Array.isArray(catalog.groups)?catalog.groups:[];
  const members=Array.isArray(catalog.members)?catalog.members:[];
  return artists.map(artist=>{
    const solo=artist.artistType==='solo';
    const linked=members.filter(m=>solo?(artist.relatedMemberIds||[]).includes(m.id):histories(m).some(h=>h.groupId===artist.id&&h.status!=='former'));
    const expected=solo?1:(Array.isArray(artist.memberRoster?.current)?artist.memberRoster.current.length:linked.length||null);
    const ages=ageSummary(linked.map(m=>fullAge(m.birthDate,today)));
    const debut=artist.soloDebutDate||artist.debutDate||null;
    const days=debut&&fullAge(debut,today)!==null?Math.round((Date.parse(today)-Date.parse(debut))/86400000):null;
    return {id:artist.id,name:artist.name||artist.nameKo||artist.id,kind:solo?'solo':'group',currentMembers:expected,
      knownBirthDates:ages.count,birthDateCoverage:expected?Math.min(1,ages.count/expected):null,
      meanCurrentAge:ages.mean,medianCurrentAge:ages.median,minCurrentAge:ages.min,maxCurrentAge:ages.max,
      debutDate:debut,yearsSinceDebut:days===null?null:Math.round(days/365.2425*100)/100,
      aliases:[artist.nameKo,artist.nameEn,...(artist.aliases||[])].filter(Boolean)};
  });
}
export function filterAndSort(rows,{query='',kind='all',key='name',direction='asc'}={}) {
  const q=query.trim().normalize('NFKC').toLocaleLowerCase(), sign=direction==='desc'?-1:1;
  return rows.filter(r=>(kind==='all'||r.kind===kind)&&(!q||[r.id,r.name,...r.aliases].some(v=>String(v).normalize('NFKC').toLocaleLowerCase().includes(q))))
    .sort((a,b)=>{const x=a[key],y=b[key],missing=v=>v==null||v==='';
      if(missing(x)||missing(y))return missing(x)&&missing(y)?String(a.id).localeCompare(String(b.id)):missing(x)?1:-1;
      const c=typeof x==='number'&&typeof y==='number'?x-y:String(x).localeCompare(String(y),'ko',{numeric:true});
      return sign*c||String(a.id).localeCompare(String(b.id));});
}