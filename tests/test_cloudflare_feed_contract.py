import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
from collectors.websub import event_request_headers, EVENT_USER_AGENT

class CloudflareFeedContract(unittest.TestCase):
    def test_private_request_headers_match_collector(self):
        h=event_request_headers('fake', {'Cloudflare-Workers-Version-Overrides':'sample'})
        self.assertEqual(h['User-Agent'],EVENT_USER_AGENT)
        self.assertEqual(h['Authorization'],'Bearer fake')
        self.assertEqual(h['Accept'],'application/json')
        self.assertNotIn('Origin',h)

    def test_deploy_probe_uses_real_collector_without_origin(self):
        spec=importlib.util.spec_from_file_location('probe',Path(__file__).resolve().parents[1]/'scripts/cloudflare-feed-deploy.py')
        m=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        with patch.object(m,'request',return_value=(403,{},b'')) as unauth, patch.object(m,'fetch_events',return_value=([],0)) as fetch:
            self.assertEqual(m.queue_test('https://example.com',{'Cloudflare-Workers-Version-Overrides':'sample'}),403)
            self.assertEqual(unauth.call_args.kwargs['headers'],{'Cloudflare-Workers-Version-Overrides':'sample'})
            fetch.assert_called_once_with('https://example.com',m.EVENT_TOKEN,0,extra_headers={'Cloudflare-Workers-Version-Overrides':'sample'})
