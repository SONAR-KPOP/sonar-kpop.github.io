// Public read optimization only; existing private writer and WebSub routes stay unchanged.
const __sonarPublicOptimizeV1=true;
let __sonarPublicVersionMemo=null;
async function __sonarPublicRead(request,db){
 const path=new URL(request.url).pathname;
 if(path==='/public/version'){
  const now=Date.now();
  // Brief isolate-local memo; never caches private queue or errors.
  if(__sonarPublicVersionMemo&&now<__sonarPublicVersionMemo.until)return __sonarFeedResponse(__sonarPublicVersionMemo.value,200,request);
  let row;
  try{row=await db.prepare("SELECT version, json_extract(payload, '$.updatedAt') AS updatedAt FROM sonar_recent_feed_v1 WHERE id=1").first();}
  catch(e){if(!String(e?.message).includes('no such table: sonar_recent_feed_v1'))throw e;}
  const value={schemaVersion:1,version:row?.version||__sonarFeedEmpty.version,updatedAt:row?.updatedAt||__sonarFeedEmpty.updatedAt};
  __sonarPublicVersionMemo={value,until:now+3000};
  return __sonarFeedResponse(value,200,request);
 }
 // Read the already serialized public snapshot without parse/stringify on every request.
 let row;
 try{row=await db.prepare('SELECT payload FROM sonar_recent_feed_v1 WHERE id=1').first();}
 catch(e){if(!String(e?.message).includes('no such table: sonar_recent_feed_v1'))throw e;}
 return new Response(request.method==='HEAD'?null:(row?.payload||JSON.stringify(__sonarFeedEmpty)),{status:200,headers:__sonarFeedResponse(null,200,request).headers});
}
