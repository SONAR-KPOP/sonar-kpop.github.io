// Optional wakeup hook for the existing verified receiver. The token is only
// used against one fixed GitHub Actions endpoint and is never sent to clients.
const __sonarDispatchAgent='SONAR-WebSub/1.0 (+https://github.com/SONARKPOP/SONAR)';
const __sonarDispatchEndpoint='https://api.github.com/repos/SONARKPOP/SONAR/actions/workflows/sonar-websub-fast.yml/dispatches';
async function __sonarWake(db,env,ctx,original,request){
 if(!env.SONAR_GITHUB_DISPATCH_TOKEN||!env.SONAR_DISPATCH_QUEUE_TOKEN)return;
 try{
  await db.prepare('CREATE TABLE IF NOT EXISTS sonar_dispatch_v1 (id INTEGER PRIMARY KEY CHECK(id=1), cursor INTEGER NOT NULL, reserved_at INTEGER NOT NULL)').run();
  await db.prepare('INSERT OR IGNORE INTO sonar_dispatch_v1 (id,cursor,reserved_at) VALUES(1,0,0)').run();
  const state=await db.prepare('SELECT cursor,reserved_at FROM sonar_dispatch_v1 WHERE id=1').first();
  const now=Date.now();
  if(!state||now-state.reserved_at<60000)return;
  // Read the original authenticated queue; a successful HTTP callback alone
  // is not proof of a new verified event. No arbitrary user payload reaches GitHub.
  const url=new URL('/events',request.url);
  url.searchParams.set('after',String(state.cursor));url.searchParams.set('limit','50');
  const probe=new Request(url,{headers:{Authorization:'Bearer '+env.SONAR_DISPATCH_QUEUE_TOKEN,Accept:'application/json','User-Agent':__sonarDispatchAgent}});
  const queueResponse=await original.fetch.call(original,probe,env,ctx);
  if(!queueResponse.ok)return;
  const queue=await queueResponse.json();
  if(!Array.isArray(queue.events)||!queue.events.length||queue.events.length>50||!Number.isSafeInteger(queue.nextCursor)||queue.nextCursor<=state.cursor)return;
  let seq=state.cursor;
  for(const event of queue.events){if(!Number.isSafeInteger(event.seq)||event.seq<=seq)return;seq=event.seq;}
  if(seq!==queue.nextCursor)return;
  // D1 compare-and-swap reserves a dispatch slot across Worker isolates.
  const lease=await db.prepare('UPDATE sonar_dispatch_v1 SET reserved_at=? WHERE id=1 AND cursor=? AND reserved_at=?').bind(now,state.cursor,state.reserved_at).run();
  if(lease.meta?.changes!==1)return;
  const reply=await fetch(__sonarDispatchEndpoint,{method:'POST',redirect:'error',headers:{Authorization:'Bearer '+env.SONAR_GITHUB_DISPATCH_TOKEN,Accept:'application/vnd.github+json','Content-Type':'application/json','User-Agent':__sonarDispatchAgent,'X-GitHub-Api-Version':'2022-11-28'},body:JSON.stringify({ref:'main'})});
  if(reply.status===204||reply.status===200){
   await db.prepare('UPDATE sonar_dispatch_v1 SET cursor=? WHERE id=1 AND cursor=? AND reserved_at=?').bind(seq,state.cursor,now).run();
  }
  // Failure retains the cursor; later notifications or scheduled collection recover.
 }catch{/* Never affect the original notification acknowledgement or log secrets. */}
}
