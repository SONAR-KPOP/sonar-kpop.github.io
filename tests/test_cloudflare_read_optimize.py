import importlib.util
import json
import sqlite3
import unittest
from pathlib import Path

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('opt',root/'scripts/cloudflare-read-optimize.py')
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class ReadOptimization(unittest.TestCase):
    def test_exact_patch_and_preservation(self):
        feed=(root/'cloudflare/receiver-feed.js').read_text()
        dispatch=(root/'cloudflare/receiver-dispatch.js').read_text()
        source='const __sonarOriginalReceiver={};\n'+feed+'\n'+dispatch
        result=m.patched(source)
        self.assertIn(dispatch,result)
        self.assertIn(m.NEW,result)
        self.assertEqual(result.count(m.MARKER),1)
        self.assertIsNone(m.patched(result))
        with self.assertRaises(RuntimeError):m.patched(source.replace(m.OLD,'different'))

    def test_metadata_projection_is_compatible_with_existing_writes(self):
        db=sqlite3.connect(':memory:')
        db.execute('CREATE TABLE sonar_recent_feed_v1 (id INTEGER PRIMARY KEY, version TEXT, payload TEXT)')
        sql="SELECT version, json_extract(payload, '$.updatedAt') AS updatedAt FROM sonar_recent_feed_v1 WHERE id=1"
        self.assertIsNone(db.execute(sql).fetchone())
        for version,stamp in [('v1','2026-12-06T01:00:00Z'),('v2','2026-12-06T02:00:00Z')]:
            db.execute('INSERT OR REPLACE INTO sonar_recent_feed_v1 VALUES(1,?,?)',(version,json.dumps({'version':version,'updatedAt':stamp,'items':[{'id':'test'}]})))
            self.assertEqual(db.execute(sql).fetchone(),(version,stamp))
