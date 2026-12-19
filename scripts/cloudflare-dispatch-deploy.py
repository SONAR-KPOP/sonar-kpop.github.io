"""Extend the already-live verified feed Worker with an optional GitHub wakeup.

This does not create or rotate a GitHub token. Require a dedicated Actions-write
credential, verify it against the fixed workflow, then stage the Worker with all
existing bindings inherited. Do not replace the proven original receiver.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path

spec=importlib.util.spec_from_file_location('feed_deploy',Path(__file__).with_name('cloudflare-feed-deploy.py'))
deploy=importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)

DISPATCH=os.environ.get('SONAR_GITHUB_DISPATCH_TOKEN','').strip()
ENDPOINT='https://api.github.com/repos/SONARKPOP/SONAR/actions/workflows/sonar-websub-fast.yml/dispatches'
NEW_BINDINGS={'SONAR_GITHUB_DISPATCH_TOKEN','SONAR_DISPATCH_QUEUE_TOKEN'}

def read_source(prefix):
    ct,body=deploy.cf(prefix,raw=True)
    if 'multipart/' in ct.lower():
        message=BytesParser(policy=policy.default).parsebytes(('Content-Type: '+ct+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+body)
        parts=list(message.iter_parts())
        if len(parts)!=1:raise RuntimeError('Unexpected multi-module source; no changes')
        return parts[0].get_payload(decode=True).decode('utf-8')
    return body.decode('utf-8')

def patched(source,db):
    pattern=r'return __sonarOriginalReceiver\.fetch\.call\(__sonarOriginalReceiver,request,env,ctx\);'
    if len(re.findall(pattern,source))!=1:raise RuntimeError('Existing verified wrapper differs; no changes')
    replacement=('const response=await __sonarOriginalReceiver.fetch.call(__sonarOriginalReceiver,request,env,ctx);'
      'if(request.method==="POST" && new URL(request.url).pathname==="/websub" && response.ok){'
      'ctx.waitUntil(__sonarWake(env['+json.dumps(db)+'],env,ctx,__sonarOriginalReceiver,request));}'
      'return response;')
    return re.sub(pattern,lambda _:replacement,source)+ '\n'+Path('cloudflare/receiver-dispatch.js').read_text(encoding='utf-8')+'\n'

def main():
    if not DISPATCH:
        raise RuntimeError('SONAR_GITHUB_DISPATCH_TOKEN unavailable to this workflow; existing production receiver unchanged')
    if not deploy.TOKEN or not deploy.EVENT_TOKEN:raise RuntimeError('Existing receiver credentials missing')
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
    source=read_source(prefix)
    if '__sonarFeedPaths' not in source or '__sonarOriginalReceiver' not in source:raise RuntimeError('Verified feed wrapper not present')
    if 'async function __sonarWake(' in source:
        print('Dispatch hook already installed; no version change.')
        return
    settings=deploy.cf(prefix+'/settings')
    bindings=settings.get('bindings',[])
    dbs=[b for b in bindings if b.get('type')=='d1']
    names={b['name'] for b in bindings}
    if len(dbs)!=1 or 'SONAR_FEED_WRITE_TOKEN' not in names or names&NEW_BINDINGS or not settings.get('compatibility_date'):
        raise RuntimeError('Unexpected existing binding inventory')
    listing=deploy.cf(prefix+'/versions?per_page=1')
    versions=listing.get('items',[]) if isinstance(listing,dict) else listing
    if not versions or versions[0]['id']!=old:raise RuntimeError('Unrecognized draft exists; no changes')
    code=patched(source,dbs[0]['name']).encode()
    with tempfile.TemporaryDirectory() as folder:
        file=Path(folder)/'worker.mjs'
        file.write_bytes(code)
        if subprocess.run(['node','--check',str(file)],capture_output=True).returncode:
            raise RuntimeError('Patched source syntax invalid')
    # This tests the actual credential with one legitimate queue collection.
    status,_,_=deploy.request(ENDPOINT,'POST',{'Authorization':'Bearer '+DISPATCH,
        'Accept':'application/vnd.github+json','Content-Type':'application/json',
        'X-GitHub-Api-Version':'2022-11-28'},b'{"ref":"main"}')
    if status not in (200,204):raise RuntimeError('GitHub dispatch credential check HTTP '+str(status))
    print('GitHub accepted fast-collection workflow dispatch.')
    if deploy.active(prefix)!=old:raise RuntimeError('Production changed concurrently')
    meta={'main_module':'worker.mjs','compatibility_date':settings['compatibility_date'],
        'compatibility_flags':settings.get('compatibility_flags',[]),
        'bindings':[{'name':b['name'],'type':'inherit','version_id':'latest'} for b in bindings]+[
        {'name':'SONAR_GITHUB_DISPATCH_TOKEN','type':'secret_text','text':DISPATCH},
        {'name':'SONAR_DISPATCH_QUEUE_TOKEN','type':'secret_text','text':deploy.EVENT_TOKEN}],
        'annotations':{'workers/message':'SONAR queue-verified GitHub dispatch hook'}}
    for key in ('limits','usage_model','observability','logpush','tail_consumers','placement'):
        if settings.get(key) is not None:meta[key]=settings[key]
    boundary='sonar-'+uuid.uuid4().hex
    def part(name,data,ctype,filename=None):
        disposition='form-data; name="'+name+'"'+('; filename="'+filename+'"' if filename else '')
        return ('--'+boundary+'\r\nContent-Disposition: '+disposition+'\r\nContent-Type: '+ctype+'\r\n\r\n').encode()+data+b'\r\n'
    payload=part('metadata',json.dumps(meta).encode(),'application/json')+part('worker.mjs',code,'application/javascript+module','worker.mjs')+('--'+boundary+'--\r\n').encode()
    candidate=deploy.cf(prefix+'/versions?bindings_inherit=strict','POST',payload,'multipart/form-data; boundary='+boundary)
    expected={(b['name'],b['type']) for b in bindings}|{(n,'secret_text') for n in NEW_BINDINGS}
    actual={(b['name'],b['type']) for b in candidate.get('resources',{}).get('bindings',[])}
    if expected!=actual:raise RuntimeError('Candidate binding inventory mismatch; not promoted')
    print('Dispatch hook staged with inherited feed and queue bindings.')
    deploy.verify_and_promote(prefix,old,candidate['id'],'MODULE')
    print('Dispatch hook deployed. Real notification delivery still needs verification.')

if __name__=='__main__':
    try:main()
    except Exception as e:
        print('::error::'+(str(e) if type(e) is RuntimeError else 'Unexpected dispatch installation error; no secret details logged'))
        sys.exit(1)
