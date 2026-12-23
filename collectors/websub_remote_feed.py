"""Publish classified WebSub changes to the receiver without another API lookup."""
import hashlib
import hmac
import json
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from .websub import NoRedirect, EVENT_USER_AGENT
from .websub_feed import make_records

def push_classified_metadata(url, token, raw_metadata, events, config, catalog):
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname!='sonar-websub-receiver.sonar-websub-receiver.workers.dev' or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('','/'):
        return
    class ExistingMetadata:
        def videos(self, ids):
            return [v for v in raw_metadata if v['id'] in ids]
    replacements,_,_=make_records(ExistingMetadata(),events,config,catalog)
    if not replacements:return
    key=hmac.new(token.encode(),b'sonar-public-feed-write-v1',hashlib.sha256).hexdigest()
    req=Request(url.rstrip('/')+'/internal/sonar-feed',data=json.dumps({'items':replacements},ensure_ascii=False).encode(),
                headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json','User-Agent':EVENT_USER_AGENT},method='POST')
    with build_opener(NoRedirect()).open(req,timeout=15) as r:
        payload=json.loads(r.read(4096))
        if not isinstance(payload.get('version'),str):raise ValueError('Invalid feed response')
    print('Cloudflare recent feed updated from verified metadata.')
