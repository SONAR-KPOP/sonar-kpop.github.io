"""Controlled maintenance window: pause public reads and fast wakeups, preserve
WebSub ingestion and D1, then deploy an optimized dispatch initialization.
Rollback to the original live version on any verification failure.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
spec=importlib.util.spec_from_file_location('dispatch_deploy',Path(__file__).with_name('cloudflare-dispatch-deploy.py'))
dispatch=importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)
d=dispatch.deploy

PUBLIC_GUARD="   if(!['GET','HEAD'].includes(request.method))return reply({error:'method not allowed'},405);"
PAUSE_GUARD=PUBLIC_GUARD+"\n   return __sonarFeedResponse({error:'maintenance'},503,request);"
WAKE_GUARD='if(request.method==="POST" && new URL(request.url).pathname==="/websub" && response.ok){'
PAUSE_WAKE='if(false && request.method==="POST" && new URL(request.url).pathname==="/websub" && response.ok){'
INIT="""  await db.prepare('CREATE TABLE IF NOT EXISTS sonar_dispatch_v1 (id INTEGER PRIMARY KEY CHECK(id=1), cursor INTEGER NOT NULL, reserved_at INTEGER NOT NULL)').run();
  await db.prepare('INSERT OR IGNORE INTO sonar_dispatch_v1 (id,cursor,reserved_at) VALUES(1,0,0)').run();"""
OPT_INIT="""  await __sonarDispatchInit(db);"""
HELPER="""// One successful schema initialization per isolate; retry on failure.
let __sonarDispatchInitPromise=null;
function __sonarDispatchInit(db){
 if(!__sonarDispatchInitPromise){
  __sonarDispatchInitPromise=(async()=>{
   await db.prepare('CREATE TABLE IF NOT EXISTS sonar_dispatch_v1 (id INTEGER PRIMARY KEY CHECK(id=1), cursor INTEGER NOT NULL, reserved_at INTEGER NOT NULL)').run();
   await db.prepare('INSERT OR IGNORE INTO sonar_dispatch_v1 (id,cursor,reserved_at) VALUES(1,0,0)').run();
  })().catch(e=>{__sonarDispatchInitPromise=null;throw e;});
 }
 return __sonarDispatchInitPromise;
}
"""
def replace_once(source,old,new):
    if source.count(old)!=1:raise RuntimeError('Expected receiver layout not found; no blind patch')
    return source.replace(old,new,1)
def pause(source):
    return replace_once(replace_once(source,PUBLIC_GUARD,PAUSE_GUARD),WAKE_GUARD,PAUSE_WAKE)
def improve(source):
    return replace_once(source,INIT,OPT_INIT)+'\n'+HELPER
def stage(prefix,base,code,message):
    if d.active(prefix)!=base:raise RuntimeError('Unexpected active version')
    settings=d.cf(prefix+'/settings')
    bindings=settings.get('bindings',[])
    names={b['name'] for b in bindings}
    if sum(b.get('type')=='d1' for b in bindings)!=1 or not {'SONAR_FEED_WRITE_TOKEN','SONAR_GITHUB_DISPATCH_TOKEN','SONAR_DISPATCH_QUEUE_TOKEN'}<=names or not settings.get('compatibility_date'):raise RuntimeError('Unexpected binding inventory')
    latest=d.cf(prefix+'/versions?per_page=1')
    rows=latest.get('items',[]) if isinstance(latest,dict) else latest
    if not rows or rows[0]['id']!=base:raise RuntimeError('Unrecognized draft; no deployment')
    with tempfile.TemporaryDirectory() as folder:
        p=Path(folder)/'worker.mjs'
        p.write_text(code,encoding='utf-8')
        if subprocess.run(['node','--check',str(p)],capture_output=True).returncode:raise RuntimeError('Patched syntax check failed')
    meta={'main_module':'worker.mjs','compatibility_date':settings['compatibility_date'],'compatibility_flags':settings.get('compatibility_flags',[]),'bindings':[{'name':b['name'],'type':'inherit','version_id':'latest'} for b in bindings],'annotations':{'workers/message':message}}
    for key in ('limits','usage_model','observability','logpush','tail_consumers','placement'):
        if settings.get(key) is not None:meta[key]=settings[key]
    boundary='sonar-'+uuid.uuid4().hex
    def part(name,data,ctype,filename=None):
        disposition='form-data; name="'+name+'"'+('; filename="'+filename+'"' if filename else '')
        return ('--'+boundary+'\r\nContent-Disposition: '+disposition+'\r\nContent-Type: '+ctype+'\r\n\r\n').encode()+data+b'\r\n'
    payload=part('metadata',json.dumps(meta).encode(),'application/json')+part('worker.mjs',code.encode(),'application/javascript+module','worker.mjs')+('--'+boundary+'--\r\n').encode()
    candidate=d.cf(prefix+'/versions?bindings_inherit=strict','POST',payload,'multipart/form-data; boundary='+boundary)
    if {(b['name'],b['type']) for b in candidate.get('resources',{}).get('bindings',[])}!={(b['name'],b['type']) for b in bindings}:raise RuntimeError('Candidate binding mismatch')
    return candidate['id']
def maintenance_check(extra=None):
    headers={'Origin':d.ORIGIN,**(extra or {})}
    for path in ('/public/version','/public/recent'):
        status,h,_=d.request(d.PUBLIC+path,headers=headers)
        if status!=503 or h.get('Access-Control-Allow-Origin')!=d.ORIGIN:raise RuntimeError('Maintenance public response not verified')
    d.queue_test(d.PUBLIC,extra)
def retry_maintenance(extra=None):
    for i in range(5):
        try:maintenance_check(extra);return
        except RuntimeError:
            if i==4:raise
            time.sleep(4)
def main():
    if not d.TOKEN or not d.EVENT_TOKEN:raise RuntimeError('Existing credentials unavailable')
    account=os.environ.get('CLOUDFLARE_ACCOUNT_ID','').strip()
    if not account:
        accounts=d.cf('/accounts?per_page=50')
        if len(accounts)!=1:raise RuntimeError('Account selection ambiguous')
        account=accounts[0]['id']
    if not re.fullmatch(r'[a-fA-F0-9]{32}',account):raise RuntimeError('Invalid account ID')
    if os.environ.get('WEBSUB_RECEIVER_URL','').rstrip('/')!=d.PUBLIC:raise RuntimeError('Receiver URL mismatch')
    prefix='/accounts/'+account+'/workers/scripts/'+d.TARGET
    old=d.active(prefix)
    d.public_test(d.PUBLIC)
    source=dispatch.read_source(prefix)
    if '__sonarPublicOptimizeV1' not in source or '__sonarOriginalReceiver' not in source:raise RuntimeError('Verified optimized receiver required')
    if '__sonarDispatchInitPromise' in source:print('Dispatch initialization already optimized; no maintenance necessary.');return
    paused=None
    improved=None
    try:
        # Validate the pause patch before touching traffic.
        paused=stage(prefix,old,pause(source),'SONAR temporary maintenance; ingestion preserved')
        split={old:100,paused:0}
        if d.active(prefix)!=old:raise RuntimeError('Concurrent deployment')
        d.deploy_set(prefix,split)
        if d.current_versions(prefix)!=split:raise RuntimeError('Maintenance staging mismatch')
        retry_maintenance({'Cloudflare-Workers-Version-Overrides':d.TARGET+'="'+paused+'"'})
        d.deploy(prefix,paused)
        retry_maintenance()
        print('Maintenance confirmed: public feed and fast dispatch paused; private queue preserved.',flush=True)
        # Only after the maintenance version is live, stage the improved server.
        improved=stage(prefix,paused,improve(source),'SONAR dispatch DB initialization optimization; restore public service')
        d.verify_and_promote(prefix,paused,improved,'MODULE')
        print('Optimized receiver restored and verified; existing D1 and secrets retained.',flush=True)
    except Exception:
        known={v for v in (old,paused,improved) if v}
        if set(d.current_versions(prefix))<=known:
            d.deploy(prefix,old)
            d.retry_test(d.PUBLIC)
            print('Original live receiver restored after failure.',flush=True)
        else:print('Unexpected concurrent deployment; automatic rollback withheld.',flush=True)
        raise
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('::error::'+(str(e) if type(e) is RuntimeError else 'Maintenance or optimization failed; inspect rollback status'))
        sys.exit(1)
