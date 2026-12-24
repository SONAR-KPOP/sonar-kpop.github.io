"""Stage and test a wrapper around the existing Worker; deploy only on passing checks.
The actual source and all bindings are read into the runner, never committed/logged.
"""
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from collectors.websub import EVENT_USER_AGENT, fetch_events

TARGET='sonar-websub-receiver'
PUBLIC='https://sonar-websub-receiver.sonar-websub-receiver.workers.dev'
API='https://api.cloudflare.com/client/v4'
ORIGIN='https://sonarkpop.github.io'
TOKEN=os.environ.get('CLOUDFLARE_API_TOKEN','')
EVENT_TOKEN=os.environ.get('WEBSUB_EVENTS_TOKEN','')
KEY=hmac.new(EVENT_TOKEN.encode(),b'sonar-public-feed-write-v1',hashlib.sha256).hexdigest()
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=build_opener(NoRedirect())

def request(url,method='GET',headers=None,body=None):
    try:
        with opener.open(Request(url,data=body,headers={'User-Agent':EVENT_USER_AGENT, 'Accept':'application/json', **(headers or {})},method=method),timeout=25) as r:
            data=r.read(8*1024*1024+1)
            if len(data)>8*1024*1024:raise RuntimeError('Response too large')
            return r.status,r.headers,data
    except HTTPError as e:
        return e.code,{},b''
    except URLError:
        raise RuntimeError('Network request failed') from None

def cf(path,method='GET',body=None,content_type='application/json',raw=False):
    headers={'Authorization':'Bearer '+TOKEN,'Accept':'*/*' if raw else 'application/json'}
    if body is not None:headers['Content-Type']=content_type
    status,headers,data=request(API+path,method,headers,body)
    if status//100!=2:raise RuntimeError('Cloudflare API HTTP '+str(status))
    if raw:return headers.get('Content-Type',''),data
    result=json.loads(data)
    if not result.get('success'):raise RuntimeError('Cloudflare API unsuccessful')
    return result['result']

def current_versions(prefix):
    rows=cf(prefix+'/deployments')['deployments']
    if not rows:raise RuntimeError('No current deployment')
    return {v['version_id']:v['percentage'] for v in rows[0]['versions']}

def active(prefix):
    versions=[{'version_id':k,'percentage':v} for k,v in current_versions(prefix).items()]
    if len(versions)!=1 or versions[0]['percentage']!=100:raise RuntimeError('Existing gradual deployment; not modified')
    return versions[0]['version_id']

def queue_test(base, extra_headers=None, expected_unauthorized=None):
    # The private queue is a server-to-server API. Use the production collector's
    # exact request, including its user agent, batch size and no browser Origin.
    headers=extra_headers or {}
    status,_,_=request(base+'/events?after=0&limit=50',headers=headers)
    if status not in (401,403,404) or (expected_unauthorized is not None and status!=expected_unauthorized):
        raise RuntimeError('Private queue unauthenticated HTTP '+str(status))
    try:
        events,cursor=fetch_events(base,EVENT_TOKEN,0,extra_headers=headers)
    except HTTPError as e:
        raise RuntimeError('Production collector queue HTTP '+str(e.code)) from None
    except (URLError,OSError,ValueError):
        raise RuntimeError('Production collector queue contract/network check failed') from None
    print('Production collector request accepted; queue schema valid.',flush=True)
    return status

def public_test(base,initialize=False,extra_headers=None,expected_unauthorized=None):
    private_headers=extra_headers or {}
    headers={'Origin':ORIGIN,**private_headers}
    # Check the candidate route before sending any authenticated request.
    status,h,raw=request(base+'/public/version',headers=headers)
    if status!=200:raise RuntimeError('Public version HTTP '+str(status))
    if h.get('Access-Control-Allow-Origin')!=ORIGIN:raise RuntimeError('Public version CORS mismatch')
    version=json.loads(raw)
    if version.get('schemaVersion')!=1 or 'items' in version or not isinstance(version.get('version'),str):raise RuntimeError('Public version contract failed')
    queue_test(base,extra_headers,expected_unauthorized)
    status,_,_=request(base+'/internal/sonar-feed','POST',{**private_headers,'Content-Type':'application/json'},b'{"items":[]}')
    if status not in (401,403):raise RuntimeError('Feed writer unauthenticated HTTP '+str(status))
    if initialize:
        status,_,_=request(base+'/internal/sonar-feed','POST',{**private_headers,'Authorization':'Bearer '+KEY,'Content-Type':'application/json'},b'{"items":[]}')
        if status!=200:raise RuntimeError('Feed initialization HTTP '+str(status))
    status,h,raw=request(base+'/public/recent',headers=headers)
    if status!=200:raise RuntimeError('Public recent HTTP '+str(status))
    if h.get('Access-Control-Allow-Origin')!=ORIGIN:raise RuntimeError('Public recent CORS mismatch')
    feed=json.loads(raw)
    status,_,raw=request(base+'/public/version',headers=headers)
    if status!=200:raise RuntimeError('Public version recheck HTTP '+str(status))
    version=json.loads(raw)
    if version.get('schemaVersion')!=1 or feed.get('schemaVersion')!=1 or feed.get('version')!=version.get('version') or not isinstance(feed.get('items'),list) or 'items' in version:raise RuntimeError('Public feed contract failed')

def deploy_set(prefix, versions):
    return cf(prefix+'/deployments','POST',json.dumps({'strategy':'percentage','versions':[{'version_id':k,'percentage':v} for k,v in versions.items()]}).encode())

def deploy(prefix,version):
    return deploy_set(prefix,{version:100})

def retry_test(base, **kwargs):
    for i in range(5):
        try:
            public_test(base,**kwargs)
            return
        except RuntimeError as e:
            print('Verification attempt '+str(i+1)+': '+str(e),flush=True)
            if i==4:raise
        except (ValueError,TypeError,KeyError):
            print('Verification attempt '+str(i+1)+': invalid JSON contract',flush=True)
            if i==4:raise RuntimeError('Invalid endpoint JSON contract')
        time.sleep(4)

def verify_and_promote(prefix,old,version,mode):
    baseline=queue_test(PUBLIC)
    print('Current production queue verified.')
    preview='https://'+version[:8]+'-'+urlsplit(PUBLIC).hostname
    routes=cf(prefix+'/subdomain')
    print('Version URL enabled: '+str(routes.get('previews_enabled')))
    ready=False
    if routes.get('previews_enabled'):
        try:
            retry_test(preview,initialize=True,expected_unauthorized=baseline)
            ready=True
        except RuntimeError:
            print('Version URL test unavailable; checking alternative route.')
    if mode=='LEGACY_STAGE_ONLY':
        if not ready:raise RuntimeError('Legacy candidate not verified; production unchanged')
        print('Legacy candidate tested; production unchanged pending review.')
        return
    if active(prefix)!=old:raise RuntimeError('Deployment changed concurrently; staged only')
    split={old:100,version:0}
    if not ready:
        # Do not enable public preview URLs or weaken Cloudflare Access.
        # Keep normal traffic on the existing version while testing the exact
        # candidate with Cloudflare's documented version override header.
        deploy_set(prefix,split)
        try:
            if current_versions(prefix)!=split:raise RuntimeError('0% deployment verification failed')
            queue_test(PUBLIC,expected_unauthorized=baseline)
            print('Candidate assigned 0% normal traffic; old version remains live.')
            retry_test(PUBLIC,initialize=True,extra_headers={'Cloudflare-Workers-Version-Overrides':TARGET+'="'+version+'"'},expected_unauthorized=baseline)
        except Exception:
            if current_versions(prefix)==split:deploy(prefix,old)
            print('Candidate verification failed; restored previous deployment.')
            raise
    print('Candidate passed queue authorization, feed initialization and CORS checks.')
    if current_versions(prefix) not in ({old:100},split):raise RuntimeError('Deployment changed concurrently; not promoted')
    deploy(prefix,version)
    try:
        retry_test(PUBLIC,expected_unauthorized=baseline)
    except Exception:
        if current_versions(prefix)=={version:100}:deploy(prefix,old)
        print('Production verification failed; prior version restored if still current.')
        raise
    print('Cloudflare receiver production deployment verified.')

def recover_candidate(prefix,old):
    # Resume only the specific staged version from the preceding successful
    # upload in run 47623407865. Do not adopt unrelated drafts.
    listing=cf(prefix+'/versions?per_page=5')
    rows=listing.get('items',[]) if isinstance(listing,dict) else listing
    if not rows:raise RuntimeError('Version list empty')
    latest=rows[0]['id']
    if latest==old:return None
    candidate=cf(prefix+'/versions/'+latest)
    original=cf(prefix+'/versions/'+old)
    created=candidate.get('metadata',{}).get('created_on','')
    if not ('2026-12-06T07:32:00'<=created<'2026-12-06T07:35:00') or candidate.get('number')!=original.get('number',-2)+1:
        raise RuntimeError('Unrecognized staged version; production unchanged')
    old_bindings=original.get('resources',{}).get('bindings',[])
    new_bindings=candidate.get('resources',{}).get('bindings',[])
    old_set={(b['name'],b['type']) for b in old_bindings}
    new_set={(b['name'],b['type']) for b in new_bindings}
    if len(old_set)!=7 or new_set!=old_set|{('SONAR_FEED_WRITE_TOKEN','secret_text')}:raise RuntimeError('Recovered binding inventory mismatch')
    if [b for b in old_bindings if b['type']=='d1']!=[b for b in new_bindings if b['type']=='d1']:raise RuntimeError('Recovered D1 binding mismatch')
    print('Identified previous staged version with preserved bindings; reusing it.')
    return latest

def main():
    if not TOKEN or not EVENT_TOKEN:raise RuntimeError('Cloudflare or WebSub secret missing')
    account=os.environ.get('CLOUDFLARE_ACCOUNT_ID','').strip()
    if not account:
        accounts=cf('/accounts?per_page=50')
        if len(accounts)!=1:raise RuntimeError('Account is ambiguous')
        account=accounts[0]['id']
    if not re.fullmatch(r'[a-fA-F0-9]{32}',account):raise RuntimeError('Invalid account identifier')
    configured=os.environ.get('WEBSUB_RECEIVER_URL','').rstrip('/')
    if configured!=PUBLIC:raise RuntimeError('Configured receiver does not exactly match confirmed Worker URL')
    prefix='/accounts/'+account+'/workers/scripts/'+TARGET
    old=active(prefix)
    recovered=recover_candidate(prefix,old)
    if recovered:
        verify_and_promote(prefix,old,recovered,'MODULE')
        return
    settings=cf(prefix+'/settings')
    bindings=settings.get('bindings',[])
    dbs=[b for b in bindings if b.get('type')=='d1']
    if len(dbs)!=1 or any(b.get('type') not in ('d1','secret_text') for b in bindings):raise RuntimeError('Unexpected binding configuration; not modified')
    if not settings.get('compatibility_date'):raise RuntimeError('Compatibility date unavailable')
    content_type,body=cf(prefix,raw=True)
    if 'multipart/' in content_type.lower():
        message=BytesParser(policy=policy.default).parsebytes(('Content-Type: '+content_type+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+body)
        parts=list(message.iter_parts())
        if len(parts)!=1:raise RuntimeError('Multi-module Worker; manual integration required')
        source=parts[0].get_payload(decode=True)
    else:source=body
    if not source or b'/websub' not in source or b'/events' not in source:raise RuntimeError('Unexpected original source')
    if b'__sonarFeedPaths' in source:
        public_test(PUBLIC)
        print('Existing feed deployment verified; no change needed.')
        return
    if any(b.get('name')=='SONAR_FEED_WRITE_TOKEN' for b in bindings):raise RuntimeError('Feed token already exists in unrecognized source')
    with tempfile.TemporaryDirectory() as directory:
        src=Path(directory)/'source.mjs';dest=Path(directory)/'worker.mjs'
        src.write_bytes(source)
        result=subprocess.run(['node','scripts/patch-cloudflare-feed.cjs',str(src),'cloudflare/receiver-feed.js',str(dest),dbs[0]['name'],json.dumps([b['name'] for b in bindings])],capture_output=True)
        if result.returncode:
            reason=result.stderr.decode(errors='replace').strip()
            if not re.fullmatch(r'[A-Z_]{1,80}',reason):reason='PATCH_TOOL_FAILURE'
            raise RuntimeError('Original module layout unsupported ('+reason+'); production unchanged')
        mode=result.stdout.decode().strip()
        if mode not in ('MODULE','LEGACY_STAGE_ONLY'):raise RuntimeError('Unexpected patch mode')
        print('Receiver format: '+mode)
        result=subprocess.run(['node','--check',str(dest)],capture_output=True)
        if result.returncode:raise RuntimeError('Patched JavaScript syntax check failed')
        code=dest.read_bytes()
    if active(prefix)!=old:raise RuntimeError('Deployment changed concurrently')
    # The scripts version API inherits only from latest. Verify it is the live version.
    latest=cf(prefix+'/versions?per_page=1')
    rows=latest.get('items',[]) if isinstance(latest,dict) else latest
    if not rows or rows[0].get('id')!=old:raise RuntimeError('Latest version differs from production; no implicit binding inheritance')
    # Bindings inherited from the known live version; never reset or expose secrets.
    meta={'main_module':'worker.mjs','compatibility_date':settings['compatibility_date'],
          'compatibility_flags':settings.get('compatibility_flags',[]),
          'bindings':[{'name':b['name'],'type':'inherit','version_id':'latest'} for b in bindings]+[{'name':'SONAR_FEED_WRITE_TOKEN','type':'secret_text','text':KEY}],
          'annotations':{'workers/message':'SONAR verified feed extension'}}
    for key in ('limits','usage_model','observability','logpush','tail_consumers','placement'):
        if settings.get(key) is not None:meta[key]=settings[key]
    boundary='sonar-'+uuid.uuid4().hex
    def part(name,data,ctype,filename=None):
        disposition='form-data; name="'+name+'"'+('; filename="'+filename+'"' if filename else '')
        return ('--'+boundary+'\r\nContent-Disposition: '+disposition+'\r\nContent-Type: '+ctype+'\r\n\r\n').encode()+data+b'\r\n'
    payload=part('metadata',json.dumps(meta).encode(),'application/json')+part('worker.mjs',code,'application/javascript+module','worker.mjs')+('--'+boundary+'--\r\n').encode()
    staged=cf(prefix+'/versions?bindings_inherit=strict','POST',payload,'multipart/form-data; boundary='+boundary)
    version=staged['id']
    actual={(b['name'],b['type']) for b in staged.get('resources',{}).get('bindings',[])}
    expected={(b['name'],b['type']) for b in bindings}|{('SONAR_FEED_WRITE_TOKEN','secret_text')}
    if actual!=expected:raise RuntimeError('Staged binding verification failed; no production change')
    print('New Cloudflare version staged; original bindings preserved.')
    verify_and_promote(prefix,old,version,mode)

if __name__=='__main__':
    try:main()
    except Exception as e:
        print('::error::'+(str(e) if type(e) is RuntimeError else 'Unexpected deployment error; inspect staged state'))
        sys.exit(1)
