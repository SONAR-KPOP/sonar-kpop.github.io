"""Enable the browser overlay only after the configured receiver proves readiness."""
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from .websub import NoRedirect

ORIGIN = 'https://sonarkpop.github.io'
MAX_BYTES = 8 * 1024 * 1024

def check_receiver(base, opener=None):
    parsed = urlsplit(base)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or any(c.isspace() for c in base)):
        raise ValueError('Expected an HTTPS base URL without credentials')
    base = base.rstrip('/')
    opener = opener or build_opener(NoRedirect())
    def read(path):
        request = Request(base + path, headers={
            'Origin': ORIGIN, 'Accept': 'application/json', 'User-Agent': 'SONAR-Feed-Readiness/1.0'})
        with opener.open(request, timeout=12) as response:
            if response.headers.get('Access-Control-Allow-Origin') not in (ORIGIN, '*'):
                raise ValueError('Browser origin not allowed')
            if 'application/json' not in response.headers.get('Content-Type','').lower():
                raise ValueError('Expected JSON response')
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('Response exceeds limit')
        result = json.loads(raw)
        if (not isinstance(result,dict) or result.get('schemaVersion') != 1
                or not isinstance(result.get('version'),str) or not result['version']):
            raise ValueError('Invalid feed schema')
        timestamp = datetime.fromisoformat(result['updatedAt'].replace('Z','+00:00'))
        if timestamp.tzinfo is None or timestamp.timestamp() > datetime.now(timezone.utc).timestamp()+60:
            raise ValueError('Invalid feed timestamp')
        return result
    for _ in range(2):
        version = read('/public/version')
        recent = read('/public/recent')
        if 'items' in version or not isinstance(recent.get('items'),list) or len(recent['items']) > 500:
            raise ValueError('Invalid public projection')
        if version['version'] == recent['version'] and version['updatedAt'] == recent['updatedAt']:
            return base
    raise ValueError('Feed changed during readiness check')

def main():
    # The existing receiver variable is already configured for the collector.
    # Only publish its address if the public, credential-free API passes checks.
    candidate = os.environ.get('WEBSUB_PUBLIC_FEED_URL') or os.environ.get('WEBSUB_RECEIVER_URL') or ''
    enabled = ''
    if candidate:
        try:
            enabled = check_receiver(candidate)
        except Exception:
            # Never print endpoint addresses, credentials, or response bodies.
            print('::warning::WebSub public feed not ready (HTTPS, API schema or CORS check failed); static archive retained.')
        else:
            print('WebSub public feed readiness verified; enabling browser overlay.')
    else:
        print('::warning::No WebSub receiver URL configured; static archive retained.')
    with open(os.environ['GITHUB_ENV'],'a',encoding='utf-8') as output:
        output.write('VITE_WEBSUB_PUBLIC_FEED_URL='+enabled+'\n')

if __name__ == '__main__':
    main()
