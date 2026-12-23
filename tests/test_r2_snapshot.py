import tempfile
import unittest
from pathlib import Path
import sqlite3
from collectors.r2_snapshot import upload,restore

class FakeStore:
    def __init__(self):self.objects={}
    def upload_file(self,path,bucket,key,ExtraArgs):self.objects[bucket,key]=Path(path).read_bytes()
    def download_file(self,bucket,key,path):Path(path).write_bytes(self.objects[bucket,key])

class R2Test(unittest.TestCase):
    def test_roundtrip_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            source,target=Path(d)/'source.db',Path(d)/'target.db'
            with sqlite3.connect(source) as db:
                db.execute('CREATE TABLE data (v INTEGER)')
                db.execute('INSERT INTO data VALUES (42)')
            store=FakeStore()
            key=upload(store,'private',source)
            restore(store,'private',key,target)
            with sqlite3.connect(target) as db:self.assertEqual(db.execute('SELECT v FROM data').fetchone(),(42,))
            store.objects['private',key]=b'bad'
            with self.assertRaises(ValueError):restore(store,'private',key,Path(d)/'bad.db')
