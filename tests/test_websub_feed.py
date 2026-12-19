import tempfile
import json
import unittest
from pathlib import Path
from collectors.websub_feed import update_feed, version_projection, public_feed_app

class FeedTests(unittest.TestCase):
    def test_duplicate_does_not_advance_version_and_remove_does(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'recent.json'
            item={'id':'youtube__abcdefghijk','observedAt':'2026-12-06T06:00:00Z','title':'A'}
            from collectors.upload_cadence import stamp
            current=stamp(item['observedAt'])
            first=update_feed(path,[item],current)
            same=update_feed(path,[{**item,'observedAt':'2026-12-06T06:00:01Z'}],current+1)
            self.assertEqual(first,same)
            edited=update_feed(path,[{**item,'title':'B'}],current+2)
            self.assertNotEqual(first['version'],edited['version'])
            removed=update_feed(path,[{'id':item['id'],'remove':True}],current+3)
            self.assertEqual(removed['items'],[])
            self.assertNotIn('items',version_projection(removed))

    def test_public_routes_are_read_only_and_do_not_expose_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'recent.json'
            update_feed(path,[])
            app=public_feed_app(path)
            def call(route,method='GET',origin='https://sonarkpop.github.io'):
                captured=[]
                body=b''.join(app({'PATH_INFO':route,'REQUEST_METHOD':method,'HTTP_ORIGIN':origin},lambda s,h:captured.append((s,dict(h)))))
                return captured[0],json.loads(body)
            (status,headers),value=call('/public/version')
            self.assertEqual(status,'200 OK')
            self.assertNotIn('items',value)
            self.assertEqual(headers['Access-Control-Allow-Origin'],'https://sonarkpop.github.io')
            self.assertEqual(call('/events')[0][0],'404 Not Found')
            self.assertEqual(call('/public/recent','POST')[0][0],'405 Method Not Allowed')
            self.assertNotIn('Access-Control-Allow-Origin',call('/public/recent',origin='https://other.example')[0][1])
