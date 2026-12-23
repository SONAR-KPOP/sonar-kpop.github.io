import io
import json
import unittest
from collectors.d1_client import D1Client

class D1ClientTest(unittest.TestCase):
    def test_read_only_inspection(self):
        def opener(req,timeout):
            self.assertEqual(json.loads(req.data)['sql'].split()[0],'SELECT')
            return io.BytesIO(json.dumps({'success':True,'result':[{'success':True,'results':[{'name':'videos','type':'table'}]}]}).encode())
        client=D1Client('a'*32,'12345678-1234-1234-1234-123456789abc','test',opener)
        self.assertEqual(client.inspect()[0]['name'],'videos')
        with self.assertRaises(ValueError):D1Client('bad','bad','test')
