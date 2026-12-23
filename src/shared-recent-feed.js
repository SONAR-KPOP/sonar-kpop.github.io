import {fetchRecentFeed,validateRecentFeed,recentFeedUrl} from './recent-feed.js';
// Share only public feed snapshots between same-origin SONAR tabs. No credentials.
const prefix='sonar.public-feed.shared.v1';
const freshness=25000;
export async function fetchSharedRecentFeed(base,catalog,previous,{signal,now=Date.now,fetcher,locks=globalThis.navigator?.locks,storage,read=fetchRecentFeed}={}){
 const root=recentFeedUrl(base);
 if(!root)return previous;
 if(storage===undefined){try{storage=globalThis.localStorage;}catch{}}
 const direct=()=>read(root,catalog,previous,{signal,fetcher,now:now()});
 // An absent browser lock API must not block normal browsing.
 if(!locks?.request||!storage||!catalog?.updatedAt)return direct();
 const key=prefix+':'+root;
 const abort=()=>{if(signal?.aborted)throw signal.reason||new Error('Aborted');};
 let entered=false;
 try{
  return await locks.request(prefix+':'+root,{mode:'exclusive',...(signal?{signal}:{})},async()=>{
   entered=true;abort();
   let saved;
   try{
    const value=JSON.parse(storage.getItem(key)||'null');
    if(value&&value.catalogVersion===catalog.updatedAt&&Number.isFinite(value.checkedAt)&&value.checkedAt<=now()){
     const feed=validateRecentFeed(value.feed,catalog,now());
     if(!previous||Date.parse(feed.updatedAt)>=Date.parse(previous.updatedAt))saved={...value,feed};
    }
   }catch{}
   if(saved&&now()-saved.checkedAt<freshness)return saved.feed;
   const next=await read(root,catalog,saved?.feed||previous,{signal,fetcher,now:now()});
   abort();
   if(next){try{storage.setItem(key,JSON.stringify({catalogVersion:catalog.updatedAt,checkedAt:now(),feed:next}));}catch{}}
   return next;
  });
 }catch(error){
  if(entered||signal?.aborted)throw error;
  return direct();
 }
}
