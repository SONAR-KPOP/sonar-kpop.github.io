// Optional read-only feed from the WebSub receiver. No credentials in the browser.
const ID=/^[A-Za-z0-9_-]{11}$/;
export function recentFeedUrl(value){
 try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password&&!u.search&&!u.hash?u.href.replace(/\/$/,''):null;}catch{return null;}
}
export function validateRecentFeed(value,catalog,now=Date.now()){
 if(value?.schemaVersion!==1||typeof value.version!=='string'||!value.version||!Array.isArray(value.items)||value.items.length>500)throw Error('Invalid recent feed');
 const stamp=Date.parse(value.updatedAt);
 if(!Number.isFinite(stamp)||stamp>now+60000)throw Error('Invalid feed timestamp');
 const groups=new Set((catalog?.groups||[]).map(g=>g.id)),members=new Set((catalog?.members||[]).map(p=>p.id));
 const channels=new Map((catalog?.channels||[]).map(c=>[c.id,c]));
 const taxonomy=catalog?.taxonomy||{};
 const items=value.items.filter(v=>{
  const ch=channels.get(v?.channelId),at=Date.parse(v?.publishedAt),observed=Date.parse(v?.observedAt);
  return v?.platform==='youtube'&&ID.test(v.platformId||'')&&v.id==='youtube__'+v.platformId&&!v.demo&&
   ch&&ch.collectionEnabled!==false&&!ch.unavailableReason&&ch.platform==='youtube'&&ch.platformId===v.sourceChannelId&&
   Array.isArray(v.groupIds)&&v.groupIds.length>0&&v.groupIds.every(id=>groups.has(id))&&Array.isArray(v.memberIds)&&v.memberIds.every(id=>members.has(id))&&
   typeof v.title==='string'&&typeof v.channelName==='string'&&Array.isArray(v.tags)&&Array.isArray(v.subtypes)&&
   Number.isFinite(at)&&at<=now+60000&&Number.isFinite(observed)&&observed<=now+60000&&now-observed<=48*3600000&&
   (taxonomy.categories||['music','own','external','shorts','live']).includes(v.category)&&(taxonomy.formats||['video','short','live']).includes(v.format)&&
   (!v.thumbnail||/^https:\/\/(?:i\.ytimg\.com|img\.youtube\.com)\//.test(v.thumbnail));
 });
 return {...value,items};
}
export function mergeRecentRows(archive,recent){
 // Keep the archive's reviewed classification for duplicates; the overlay fills
 // missing IDs only. Filters and block policy run after this union.
 const byId=new Map(archive.map(v=>[v.id,v]));
 for(const v of recent||[])if(!byId.has(v.id))byId.set(v.id,v);
 return [...byId.values()];
}
export function newestContentTime(archiveTime,items){
 const times=[archiveTime,...items.map(v=>v.observedAt)].filter(v=>Number.isFinite(Date.parse(v)));
 return times.sort((a,b)=>Date.parse(b)-Date.parse(a))[0]||archiveTime;
}
export async function fetchRecentFeed(base,catalog,previous,{fetcher=fetch,signal,now=Date.now()}={}){
 const root=recentFeedUrl(base);if(!root)return previous;
 const read=async path=>{const r=await fetcher(root+path,{cache:'no-store',credentials:'omit',redirect:'error',signal,headers:{Accept:'application/json'}});if(!r.ok)throw Error('Recent feed unavailable');return r.json();};
 const version=await read('/public/version');
 if(version?.schemaVersion!==1||typeof version.version!=='string'||!version.version)throw Error('Invalid version');
 if(previous?.version===version.version)return validateRecentFeed(previous,catalog,now);
 const feed=validateRecentFeed(await read('/public/recent'),catalog,now);
 if(feed.version!==version.version)throw Error('Feed changed during request; retry');
 if(previous&&Date.parse(feed.updatedAt)<Date.parse(previous.updatedAt))return validateRecentFeed(previous,catalog,now);
 return feed;
}

// Preserve loaded archive pages, but surface genuinely new overlay IDs above them.
export function prioritizeRecentRows(filtered,pinned,recent,limit){
 const liveIds=new Set(recent.map(v=>v.id));
 const pinnedIds=new Set(pinned.map(v=>v.id));
 const incoming=filtered.filter(v=>liveIds.has(v.id)&&!pinnedIds.has(v.id));
 const first=[...incoming,...pinned];
 const seen=new Set(first.map(v=>v.id));
 return [...first,...filtered.filter(v=>!seen.has(v.id))].slice(0,limit);
}
