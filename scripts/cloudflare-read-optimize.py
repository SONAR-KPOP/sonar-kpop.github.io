"""Upgrade only the public read path of the verified live receiver.
No schema migration, new bindings, new billable services or secret changes.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

spec=importlib.util.spec_from_file_location('dispatch_deploy',Path(__file__).with_name('cloudflare-dispatch-deploy.py'))
dispatch=importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)
deploy=dispatch.deploy
OLD="   const feed=await __sonarFeedRead(db);\n   return reply(path==='/public/version'?{schemaVersion:1,version:feed.version,updatedAt:feed.updatedAt}:feed,200);"
NEW="   if(path==='/public/version')return reply(await __sonarFeedVersion(db),200);\n   return reply(await __sonarFeedRead(db),200);"
HELPER="// Lightweight public polling path; do not transfer or parse the full JSON in the Worker.\nasync function __sonarFeedVersion(db){\n try{\n  const row=await db.prepare(\"SELECT version, json_extract(payload, '$.updatedAt') AS updatedAt FROM sonar_recent_feed_v1 WHERE id=1\").first();\n  return row?{schemaVersion:1,version:row.version,updatedAt:row.updatedAt}:{schemaVersion:1,version:__sonarFeedEmpty.version,updatedAt:__sonarFeedEmpty.updatedAt};\n }catch(e){\n  if(String(e?.message).includes('no such table: sonar_recent_feed_v1'))return {schemaVersion:1,version:__sonarFeedEmpty.version,updatedAt:__sonarFeedEmpty.updatedAt};\n  throw e;\n }\n}\n"
MARKER='async function __sonarFeedVersion(db){'

def patched(source):
    if MARKER in source:
        if NEW not in source or source.count(MARKER)!=1:raise RuntimeError('Unrecognized optimized source')
        return None
    if source.count(OLD)!=1 or source.count('async function __sonarFeedRoute(request,db,token){')!=1:
        raise RuntimeError('Verified feed source does not match; production unchanged')
    if 'async function __sonarWake(' not in source or '__sonarOriginalReceiver' not in source:
        raise RuntimeError('Verified dispatch wrapper missing; production unchanged')
    return source.replace(OLD,NEW,1).replace('async function __sonarFeedRoute(request,db,token){',HELPER+'async function __sonarFeedRoute(request,db,token){',1)

def main():
    if not deploy.TOKEN or not deploy.EVENT_TOKEN:raise RuntimeError('Receiver credentials missing')
    account=os.environ.get('CLOUDFLARE_ACCOUNT_ID','').strip()
    if not account:
        accounts=deploy.cf('/accounts?per_page=50')
        if len(accounts)!=1:raise RuntimeError('Account selection ambiguous')
        account=accounts[0]['id']
    if not re.fullmatch(r'[a-fA-F0-9]{32}',account):raise RuntimeError('Invalid account ID')
    if os.environ.get('WEBSUB_RECEIVER_URL','').rstrip('/')!=deploy.PUBLIC:raise RuntimeError('Receiver URL mismatch')
    prefix='/accounts/'+account+'/workers/scripts/'+deploy.TARGET
    old=deploy.active(prefix)
    deploy.public_test(deploy.PUBLIC)
    source=dispatch.read_source(prefix)
    code=patched(source)
    if code is None:
        print('Public read optimization already installed; production unchanged.')
        return
    settings=deploy.cf(prefix+'/settings')
    bindings=settings.get('bindings',[])
    names={b['name'] for b in bindings}
    if len([b for b in bindings if b['type']=='d1'])!=1 or not {'SONAR_FEED_WRITE_TOKEN','SONAR_GITHUB_DISPATCH_TOKEN','SONAR_DISPATCH_QUEUE_TOKEN'}<=names or not settings.get('compatibility_date'):
        raise RuntimeError('Unexpected binding inventory')
    listing=deploy.cf(prefix+'/versions?per_page=1')
    versions=listing.get('items',[]) if isinstance(listing,dict) else listing
    if not versions or versions[0]['id']!=old or deploy.active(prefix)!=old:raise RuntimeError('Production or latest version changed; no deployment')
    with tempfile.TemporaryDirectory() as folder:
        file=Path(folder)/'worker.mjs'
        file.write_text(code,encoding='utf-8')
        if subprocess.run(['node','--check',str(file)],capture_output=True).returncode:raise RuntimeError('Optimized source syntax invalid')
    meta={'main_module':'worker.mjs','compatibility_date':settings['compatibility_date'],
        'compatibility_flags':settings.get('compatibility_flags',[]),
        'bindings':[{'name':b['name'],'type':'inherit','version_id':'latest'} for b in bindings],
        'annotations':{'workers/message':'SONAR lightweight version query'}}
    for key in ('limits','usage_model','observability','logpush','tail_consumers','placement'):
        if settings.get(key) is not None:meta[key]=settings[key]
    boundary='sonar-'+uuid.uuid4().hex
    def part(name,data,ctype,filename=None):
        disposition='form-data; name="'+name+'"'+('; filename="'+filename+'"' if filename else '')
        return ('--'+boundary+'\r\nContent-Disposition: '+disposition+'\r\nContent-Type: '+ctype+'\r\n\r\n').encode()+data+b'\r\n'
    payload=part('metadata',json.dumps(meta).encode(),'application/json')+part('worker.mjs',code.encode(),'application/javascript+module','worker.mjs')+('--'+boundary+'--\r\n').encode()
    candidate=deploy.cf(prefix+'/versions?bindings_inherit=strict','POST',payload,'multipart/form-data; boundary='+boundary)
    expected={(b['name'],b['type']) for b in bindings}
    actual={(b['name'],b['type']) for b in candidate.get('resources',{}).get('bindings',[])}
    if expected!=actual:raise RuntimeError('Candidate binding inventory mismatch; not promoted')
    print('Lightweight version query staged; original queue and dispatch preserved.')
    deploy.verify_and_promote(prefix,old,candidate['id'],'MODULE')

if __name__=='__main__':
    try:main()
    except Exception as e:
        print('::error::'+(str(e) if type(e) is RuntimeError else 'Unexpected read optimization error; no secret details logged'))
        sys.exit(1)
