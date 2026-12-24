import tempfile
import unittest
from pathlib import Path
from collectors.registry_sqlite import connect
from collectors.collection_core import put,get
from collectors.dirty_queue import enqueue,pending
from collectors.sqlite_snapshot import snapshot
from datetime import datetime,timezone

class SnapshotTest(unittest.TestCase):
    def test_cache_queue_restore(self):
        with tempfile.TemporaryDirectory() as d:
            source,backup,restored=[Path(d)/n for n in ('source.db','backup.db','restored.db')]
            db=connect(source)
            now=datetime.now(timezone.utc)
            with db:
                put(db,'test','key',{'a':1},now,7)
                enqueue(db,'person','p1',1)
            checksum=snapshot(source,backup)
            db.close()
            with self.assertRaises(ValueError):snapshot(backup,restored,'wrong')
            snapshot(backup,restored,checksum)
            db=connect(restored)
            try:
                self.assertEqual(get(db,'test','key',now)[0],{'a':1})
                self.assertEqual(pending(db),[('person','p1',1)])
            finally:db.close()
            with self.assertRaises(FileExistsError):snapshot(source,backup)
