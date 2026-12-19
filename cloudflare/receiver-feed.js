// Appended to a verified module Worker. Existing routes remain delegated.
const __sonarFeedPaths=new Set(['/public/recent','/public/version','/internal/sonar-feed']);
const __sonarFeedEmpty={schemaVersion:1,version:'empty-v1',updatedAt:'1970-01-01T00:00:00.000Z',items:[]};
const __sonarFeedOrigin='https://sonarkpop.github.io';
const __sonarFeedTable='sonar_recent_feed_v1';
const __sonarFeedLimit=480000;
function __sonarFeedResponse(value,status=200,request){
 const headers={'content-type':'application/json; charset=utf-8','cache-control':'no-store','x-content-type-options':'nosniff','vary':'Origin'};
 if(request.headers.get('Origin')===__sonarFeedOrigin)headers['access-control-allow-origin']=__sonarFeedOrigin;
 return new Response(request.method==='HEAD'?null:JSON.stringify(value),{status,headers});
}
async function __sonarFeedRead(db){
 try{
  const row=await db.prepare('SELECT payload FROM sonar_recent_feed_v1 WHERE id=1').first();
  return row?JSON.parse(row.payload):__sonarFeedEmpty;
 }catch(e){
  if(String(e?.message).includes('no such table: sonar_recent_feed_v1'))return __sonarFeedEmpty;
  throw e;
 }
}
async function __sonarFeedHash(value){
 const bytes=new TextEncoder().encode(value);
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
}
function __sonarFeedItem(v,now){
 if(!v||typeof v!=='object'||!/^youtube__[A-Za-z0-9_-]{11}$/.test(v.id||''))return false;
 if(v.remove===true)return true;
 const at=Date.parse(v.observedAt),published=Date.parse(v.publishedAt);
 return v.platform==='youtube'&&v.id==='youtube__'+v.platformId&&/^UC[A-Za-z0-9_-]{22}$/.test(v.sourceChannelId||'')&&
  typeof v.channelId==='string'&&typeof v.title==='string'&&typeof v.channelName==='string'&&
  Array.isArray(v.groupIds)&&v.groupIds.length>0&&Array.isArray(v.memberIds)&&Array.isArray(v.tags)&&Array.isArray(v.subtypes)&&
  ['music','own','external','shorts'].includes(v.category)&&['video','short','live'].includes(v.format)&&
  Number.isFinite(at)&&at<=now+60000&&now-at<=48*3600000&&Number.isFinite(published)&&published<=now+60000&&!v.demo;
}
async function __sonarFeedRoute(request,db,token){
 const path=new URL(request.url).pathname,reply=(v,s)=>__sonarFeedResponse(v,s,request);
 try{
  if(path!=='/internal/sonar-feed'){
   if(!['GET','HEAD'].includes(request.method))return reply({error:'method not allowed'},405);
   const feed=await __sonarFeedRead(db);
   return reply(path==='/public/version'?{schemaVersion:1,version:feed.version,updatedAt:feed.updatedAt}:feed,200);
  }
  if(request.method!=='POST')return reply({error:'method not allowed'},405);
  // Compare fixed-length digests to avoid leaking the credential through timing.
  const supplied=request.headers.get('authorization')||'';
  if(typeof token!=='string'||!token||supplied.length>256)return reply({error:'unauthorized'},401);
  const [a,b]=await Promise.all([__sonarFeedHash(supplied),__sonarFeedHash('Bearer '+token)]);
  let mismatch=0;for(let i=0;i<a.length;i++)mismatch|=a.charCodeAt(i)^b.charCodeAt(i);
  if(mismatch)return reply({error:'unauthorized'},401);
  const size=Number(request.headers.get('content-length')||0);
  if(size>__sonarFeedLimit)return reply({error:'too large'},413);
  const reader=request.body?.getReader();if(!reader)return reply({error:'missing body'},400);
  let bytes=0;const chunks=[];
  while(true){const {value,done}=await reader.read();if(done)break;bytes+=value.byteLength;if(bytes>__sonarFeedLimit){await reader.cancel();return reply({error:'too large'},413)}chunks.push(value);}
  const joined=new Uint8Array(bytes);let offset=0;for(const chunk of chunks){joined.set(chunk,offset);offset+=chunk.length;}
  let input;try{input=JSON.parse(new TextDecoder().decode(joined));}catch{return reply({error:'invalid JSON'},400)}
  const now=Date.now();
  if(!Array.isArray(input?.items)||input.items.length>50||!input.items.every(v=>__sonarFeedItem(v,now)))return reply({error:'invalid records'},400);
  // New table only. Existing queue, subscriptions and cursor tables are untouched.
  await db.prepare('CREATE TABLE IF NOT EXISTS sonar_recent_feed_v1 (id INTEGER PRIMARY KEY CHECK(id=1), version TEXT NOT NULL, payload TEXT NOT NULL)').run();
  await db.prepare('INSERT OR IGNORE INTO sonar_recent_feed_v1(id,version,payload) VALUES(1,?,?)').bind(__sonarFeedEmpty.version,JSON.stringify(__sonarFeedEmpty)).run();
  const comparable=v=>JSON.stringify(Object.fromEntries(Object.entries(v).filter(([k])=>k!=='observedAt').sort(([a],[b])=>a.localeCompare(b))));
  for(let attempt=0;attempt<4;attempt++){
   const old=await __sonarFeedRead(db);
   const byId=new Map(old.items.filter(v=>now-Date.parse(v.observedAt)<=48*3600000).map(v=>[v.id,v]));
   let changed=false;
   for(const v of input.items){const previous=byId.get(v.id);if(v.remove===true){if(byId.delete(v.id))changed=true;continue;}
    if(previous&&(Date.parse(v.observedAt)<Date.parse(previous.observedAt)||comparable(previous)===comparable(v)))continue;
    byId.set(v.id,v);changed=true;
   }
   const items=[...byId.values()].sort((a,b)=>Date.parse(b.observedAt)-Date.parse(a.observedAt)||a.id.localeCompare(b.id)).slice(0,500);
   while(new TextEncoder().encode(JSON.stringify(items)).length>__sonarFeedLimit&&items.length)items.pop();
   const version=await __sonarFeedHash(JSON.stringify(items));
   if(JSON.stringify(items)===JSON.stringify(old.items))return reply({version:old.version,changed:false},200);
   const feed={schemaVersion:1,version,updatedAt:changed?new Date().toISOString():old.updatedAt,items};
   const result=await db.prepare('UPDATE sonar_recent_feed_v1 SET version=?,payload=? WHERE id=1 AND version=?').bind(version,JSON.stringify(feed),old.version).run();
   if(result.meta?.changes===1)return reply({version,changed},200);
  }
  return reply({error:'concurrent update; retry'},409);
 }catch{return reply({error:'feed unavailable'},503);}
}
