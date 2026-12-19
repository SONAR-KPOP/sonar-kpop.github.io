"""Read-only Cloudflare access probe. Never print code, binding names or values."""
import hashlib
import json
import os
import re
import sys
from email import policy
from email.parser import BytesParser
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

TARGET = 'sonar-websub-receiver'
ROOT = 'https://api.cloudflare.com/client/v4'
TOKEN = os.environ.get('CLOUDFLARE_API_TOKEN','').strip()

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = build_opener(NoRedirect())

def fetch(path, raw=False):
    req = Request(ROOT + path, headers={'Authorization': 'Bearer ' + TOKEN,
        'Accept': '*/*' if raw else 'application/json'})
    try:
        with opener.open(req, timeout=20) as response:
            body = response.read(8*1024*1024+1)
            if len(body)>8*1024*1024:
                raise RuntimeError('Response exceeds inspection limit')
            if raw:
                return response.headers.get('Content-Type',''), body
    except HTTPError as e:
        raise RuntimeError('Cloudflare API HTTP '+str(e.code)) from None
    except URLError:
        raise RuntimeError('Cloudflare API network error') from None
    result = json.loads(body)
    if not result.get('success'):
        raise RuntimeError('Cloudflare API request unsuccessful')
    return result['result']

def main():
    if not TOKEN:
        raise RuntimeError('CLOUDFLARE_API_TOKEN is not registered')
    account = os.environ.get('CLOUDFLARE_ACCOUNT_ID','').strip()
    if account:
        if not re.fullmatch(r'[a-fA-F0-9]{32}',account):
            raise RuntimeError('Invalid CLOUDFLARE_ACCOUNT_ID')
    else:
        accounts = fetch('/accounts?per_page=50')
        if len(accounts)!=1:
            raise RuntimeError('Set CLOUDFLARE_ACCOUNT_ID; account selection is ambiguous')
        account = accounts[0]['id']
    print('Cloudflare account access: verified')
    prefix = '/accounts/'+account+'/workers/scripts/'+TARGET
    settings = fetch(prefix+'/settings')
    print('Target Worker settings read: success')
    bindings = settings.get('bindings',[])
    kinds = sorted({str(b.get('type','unknown')) for b in bindings})
    allowed = {'kv_namespace','durable_object_namespace','d1','r2_bucket','secret_text','plain_text','service','queue','json','analytics_engine','ai','wasm_module','hyperdrive','vectorize','workflow','version_metadata'}
    print('Binding types: '+', '.join(k if k in allowed else 'other' for k in kinds))
    print('Binding count: '+str(len(bindings)))
    content_type, body = fetch(prefix,raw=True)
    if not body or content_type.startswith('application/json'):
        raise RuntimeError('Worker source was not returned')
    modules = []
    if 'multipart/' in content_type.lower():
        message=BytesParser(policy=policy.default).parsebytes(
            ('Content-Type: '+content_type+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+body)
        modules=[p.get_payload(decode=True) or b'' for p in message.iter_parts()]
    else:
        modules=[body]
    source = b'\n'.join(modules)
    print('Worker source read: success')
    print('Source bytes: '+str(len(body)))
    print('Module parts: '+str(len(modules)))
    print('Module syntax detected: '+str(b'export default' in source))
    for route in ('/websub','/events','/public/recent','/public/version'):
        print('Route literal '+route+': '+str(route.encode() in source))
    print('No Cloudflare changes made; existing deployment retained.')

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        # Only display our controlled errors. API bodies and source are never logged.
        print('::error::'+(str(e) if type(e) is RuntimeError else 'Unexpected inspection error'))
        sys.exit(1)
