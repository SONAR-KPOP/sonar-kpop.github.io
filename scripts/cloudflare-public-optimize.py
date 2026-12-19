"""Optimize only the public read branch of the verified live receiver.
Stage with all bindings inherited, test at zero normal traffic, then promote.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('dispatch_deploy',Path(__file__).with_name('cloudflare-dispatch-deploy.py'))
dispatch=importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)
deploy=dispatch.deploy
OLD_READ="""   const feed=await __sonarFeedRead(db);
   return reply(path==='/public/version'?{schemaVersion:1,version:feed.version,updatedAt:feed.updatedAt}:feed,200);"""
OLD_WRITE="if(result.meta?.changes===1)return reply({version,changed},200);"
def patch(source):
    if '__sonarPublicOptimizeV1' in source:return None
    if '__sonarOriginalReceiver' not in source or 'async function __sonarWake(' not in source:
        raise RuntimeError('Verified receiver and dispatch hook required; unchanged')
    if source.count(OLD_READ)!=1 or source.count(OLD_WRITE)!=1:
        raise RuntimeError('Public feed layout differs; production unchanged')
    return source.replace(OLD_READ,'   return await __sonarPublicRead(request,db);').replace(OLD_WRITE,'if(result.meta?.changes===1){__sonarPublicVersionMemo=null;return reply({version,changed},200);}')+'\n'+Path('cloudflare/receiver-public-optimized.js').read_text(encoding='utf-8')+'\n'
def main():
    if not deploy.TOKEN or not deploy.EVENT_TOKEN:raise RuntimeError('Existing credentials missing')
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
    code=patch(source)
    if code is None:
        print('Public optimization already installed; no changes.')
        return
    settings=deploy.cf(prefix+'/settings')
    bindings=settings.get('bindings',[])
    names={b['name'] for b in bindings}
    if sum(b.get('type')=='d1' for b in bindings)!=1 or not {'SONAR_FEED_WRITE_TOKEN','SONAR_GITHUB_DISPATCH_TOKEN','SONAR_DISPATCH_QUEUE_TOKEN'}<=names or not settings.get('compatibility_date'):
        raise RuntimeError('Unexpected binding inventory; unchanged')
    listing=deploy.cf(prefix+'/versions?per_page=1')
    versions=listing.get('items',[]) if isinstance(listing,dict) else listing
    if not versions or versions[0]['id']!=old:raise RuntimeError('Unrecognized draft; unchanged')
    with tempfile.TemporaryDirectory() as folder:
        file=Path(folder)/'worker.mjs'
        file.write_text(code,encoding='utf-8')
        if subprocess.run(['node','--check',str(file)],capture_output=True).returncode:raise RuntimeError('Patched source syntax invalid')
    if deploy.active(prefix)!=old:raise RuntimeError('Concurrent production change')
    meta={'main_module':'worker.mjs','compatibility_date':settings['compatibility_date'],
        'compatibility_flags':settings.get('compatibility_flags',[]),
        'bindings':[{'name':b['name'],'type':'inherit','version_id':'latest'} for b in bindings],
        'annotations':{'workers/message':'SONAR public read optimization; private routes preserved'}}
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
    if actual!=expected:raise RuntimeError('Candidate binding inventory mismatch; not promoted')
    print('Public read optimization staged; all bindings preserved.')
    deploy.verify_and_promote(prefix,old,candidate['id'],'MODULE')
    print('Public read optimization verified. Real traffic savings not yet measured.')
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('::error::'+(str(e) if type(e) is RuntimeError else 'Unexpected public optimization error; no secret details logged'))
        sys.exit(1)
