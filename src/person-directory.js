import {artistInitials} from './directory-shortcuts.js';

const regions=new Intl.DisplayNames(['ko'],{type:'region'});
const countries={'대한민국':'KR','한국':'KR','South Korea':'KR','Korea':'KR','일본':'JP','Japan':'JP','중국':'CN','중화인민공화국':'CN','China':'CN',
 '인도':'IN','India':'IN','인도네시아':'ID','Indonesia':'ID','홍콩':'HK','Hong Kong':'HK','마카오':'MO','Macau':'MO','싱가포르':'SG','Singapore':'SG','대만':'TW','중화민국':'TW','Taiwan':'TW','태국':'TH','Thailand':'TH','미국':'US','United States':'US','캐나다':'CA','Canada':'CA','호주':'AU','Australia':'AU'};
const normalize=value=>String(value||'').normalize('NFKC').toLowerCase().replace(/\s+/g,'');
export function nationalityView(value,language='ko'){
 const supplied=typeof value==='string'?value:value?.code||value?.countryCode||value?.name||'';
 const exact=String(supplied).normalize('NFKC').trim();
 const code=Object.entries(countries).find(([name])=>name.toLowerCase()===exact.toLowerCase())?.[1]||(/^[a-z]{2}$/i.test(exact)?exact.toUpperCase():'');
 let name=typeof value==='object'?value.name:undefined;
 if(code&&!name){try{name=(language==='ko'?regions:new Intl.DisplayNames([language],{type:'region'})).of(code);}catch{}}
 if(language==='ko'&&['TW','CN'].includes(code))name={TW:'대만',CN:'중국'}[code];
 return {code,flag:code?[...code].map(char=>String.fromCodePoint(127397+char.charCodeAt(0))).join(''):'',name:name||supplied||'미확인'};
}

export function legalNamesFor(person){
 const raw=person.legalNames;
 const rows=Array.isArray(raw)?raw.map(v=>typeof v==='string'?{lang:'und',text:v}:{lang:v.lang||v.language||'und',text:v.text||v.name}):
  raw&&typeof raw==='object'?Object.entries(raw).map(([lang,value])=>({lang,text:typeof value==='string'?value:value?.text||value?.name})):[];
 if(person.legalNameHistory?.length){
  const former=new Set(person.formerLegalNames||[]);
  const values=person.legalNameHistory.filter(h=>h.status!=='former'&&!former.has(h.value));
  for(const h of values)if(!rows.some(r=>r.text===h.value))rows.push({text:h.value,lang:h.language||'und'});
  for(let i=rows.length-1;i>=0;i--)if(former.has(rows[i].text)||rows[i].text?.includes('→'))rows.splice(i,1);
 }
 const preferred=person.preferredLegalNameLanguages||[];
 return rows.filter(v=>v.text).sort((a,b)=>{
  const rank=lang=>preferred.includes(lang)?preferred.indexOf(lang):preferred.length;
  return rank(a.lang)-rank(b.lang);
 });
}

function displayName(record){
 if(record.profileSources?.name?.verificationStatus==='manual_reviewed')return record.name;
 return record.nameEn||record.aliases?.find(name=>/[a-z]/i.test(name)&&/^[\x20-\x7E]+$/.test(name))||record.name;
}

function applyReviewedBirthday(person, profile){
 const incoming=profile.profileSources?.birthDate;
 const current=person.profileSources?.birthDate;
 if(!profile.birthDate||incoming?.verificationStatus!=='manual_reviewed')return;
 if(current?.verificationStatus==='manual_reviewed'&&
  String(current.savedAt||current.checkedAt||'')>=String(incoming.savedAt||incoming.checkedAt||''))return;
 person.birthDate=profile.birthDate;
 person.birthDatePrecision=profile.birthDatePrecision;
 person.profileSources={...person.profileSources,birthDate:incoming};
}
function membership(member,group){
 const history=(member.membershipHistory||[]).filter(h=>h.groupId===group.id);
 const latest=history.map((h,index)=>({...h,index})).sort((a,b)=>String(a.sourceCheckedAt||a.startDate||'').localeCompare(String(b.sourceCheckedAt||b.startDate||''))||a.index-b.index).at(-1);
 const names=[member.name,...member.aliases||[]].map(normalize),roster=group.memberRoster;
 let status=latest?.status||'unknown';
 if(!latest&&roster){
  if(roster.linked?.some(name=>names.includes(normalize(name))))status='linked';
  else if(roster.former?.some(name=>names.includes(normalize(name))))status='former';
  else if(roster.current?.some(name=>names.includes(normalize(name))))status=roster.lineup==='last'?'last-known':'current';
 }
 if(status==='current'&&(group.groupStatus==='disbanded'||roster?.lineup==='last'))status='last-known';
 return {groupId:group.id,name:group.name,status,debutDate:group.debutDate||null,debutYear:group.debutYear||null,
  joinedAt:latest?.startDate||null,leftAt:latest?.endDate||null,sourceUrl:latest?.sourceUrl||null};
}

export function personDirectory(catalog={}){
 catalog=catalog||{};
 const groups=new Map((catalog.groups||[]).map(group=>[group.id,group]));
 const people=new Map();
 const byMember=new Map((catalog.members||[]).map(member=>[member.id,member]));
 const primaryId=id=>{
  const target=byMember.get(id)?.reviewedMemberId;
  return groups.has(byMember.get(target)?.groupId)?target:id;
 };
 for(const member of catalog.members||[]){
  const parent=groups.get(member.groupId);
  if(!parent)continue;
  const id=primaryId(member.id),primary=byMember.get(id);
  const row=people.get(id)||{...primary,id,personId:id,name:displayName(primary),
   nameKo:primary.profileSources?.name?.verificationStatus==='manual_reviewed'&&/[가-힣]/.test(primary.name)?primary.name:
    primary.nameKo||([primary.name,...primary.aliases||[]].find(name=>/[가-힣]/.test(name))),
   aliases:[...new Set([primary.name,...primary.aliases||[]])],memberships:[],soloIds:[],soloArtists:[],soloDebuts:[],identityPending:false};
  row.aliases=[...new Set([...row.aliases,member.name,...member.aliases||[]])];
  if(!row.birthDate&&member.birthDate){
   row.birthDate=member.birthDate;row.birthDatePrecision=member.birthDatePrecision;
   row.profileSources={...row.profileSources,birthDate:member.profileSources?.birthDate};
  }
  const ids=new Set([member.groupId,...(member.membershipHistory||[]).map(h=>h.groupId)]);
  for(const id of ids)if(groups.has(id)&&!row.memberships.some(h=>h.groupId===id)){
   const relation=membership(member,groups.get(id));
   const ended=member.priorGroups?.find(h=>h.groupId===id&&h.endDate&&h.sourceType==='music-profile');
   if(ended)Object.assign(relation,{status:'former',leftAt:ended.endDate,sourceUrl:ended.sourceUrl});
   if(id===member.groupId&&member.reviewedActivity){
    Object.assign(relation,member.reviewedActivity,{debutDate:null,debutYear:null});
   }
   row.memberships.push(relation);
  }
  people.set(id,row);people.set(member.id,row);
 }
 const members=[...new Set(people.values())];
 const solos=[];
 for(const artist of catalog.groups||[]){
  if(artist.artistType!=='solo')continue;
  const links=artist.reviewedMemberId&&people.has(artist.reviewedMemberId)?[artist.reviewedMemberId]:artist.relatedMemberIds||[];
  const linked=[...new Set(links.filter(id=>people.has(id)).map(primaryId))];
  const identified=linked.length===1,standalone=!artist.relatedMemberIds?.length&&!artist.relatedGroupIds?.length&&!artist.previousGroupIds?.length;
  const id=identified?linked[0]:artist.id;
  let row=people.get(id);
  if(!row){
   row={...artist.personProfile,id,personId:standalone?id:null,name:displayName(artist),nameKo:artist.nameKo||[artist.name,...artist.aliases||[]].find(name=>/[가-힣]/.test(name)),
    aliases:[artist.name,...artist.aliases||[]],memberships:[],soloIds:[],soloArtists:[],soloDebuts:[],identityPending:!standalone};
   people.set(id,row);
  }
  const profile=artist.personProfile||{};
  applyReviewedBirthday(row,profile);
  const empty=value=>value==null||value===''||(typeof value==='object'&&Object.keys(value).length===0);
  for(const field of ['birthDate','birthDatePrecision','legalNames','nationalities','birthPlace','preferredLegalNameLanguages','officialLinks','agencyHistory','educationHistory','programHistory']){
   if(empty(row[field])&&!empty(profile[field])){
    row[field]=profile[field];
    if(profile.profileSources?.[field])row.profileSources={...row.profileSources,[field]:profile.profileSources[field]};
   }else if(!empty(profile[field])&&JSON.stringify(row[field])!==JSON.stringify(profile[field])){
    row.profileConflicts=[...new Set([...row.profileConflicts||[],field])];
   }
  }
  row.soloIds.push(artist.id);row.soloArtists.push(artist);
  row.aliases=[...new Set([...row.aliases,artist.name,...artist.aliases||[]])];
  row.soloDebuts.push({artistId:artist.id,name:artist.name,date:artist.soloDebutDate||artist.debutDate||null,year:artist.debutYear||null});
  for(const gid of new Set([...artist.relatedGroupIds||[],...artist.previousGroupIds||[]])){
   if(!groups.has(gid)||row.memberships.some(m=>m.groupId===gid))continue;
   const group=groups.get(gid);
   row.memberships.push({groupId:gid,name:group.name,status:artist.previousGroupIds?.includes(gid)?'former':'linked',debutDate:group.debutDate||null,debutYear:group.debutYear||null});
  }
  if(!solos.includes(row))solos.push(row);
 }
 return {members,solos,people,groups};
}

export function personMatches(person,query){
 const needle=normalize(query);
 return !needle||[person.name,person.nameKo,...person.aliases,...person.formerStageNames||[],...person.formerLegalNames||[],...(person.priorGroups||[]).map(g=>g.name),...legalNamesFor(person).map(v=>v.text),...person.memberships.map(g=>g.name),...person.soloArtists.map(g=>g.name)]
  .some(value=>normalize(value).includes(needle));
}

export function initialSections(rows,selected=''){
 const buckets=new Map();
 for(const row of rows){
  const initial=selected||artistInitials(row)[0]||'기호';
  if(!buckets.has(initial))buckets.set(initial,[]);
  buckets.get(initial).push(row);
 }
 return [...buckets].sort(([a],[b])=>a.localeCompare(b,'ko',{numeric:true})).map(([letter,items])=>({letter,items}));
}
