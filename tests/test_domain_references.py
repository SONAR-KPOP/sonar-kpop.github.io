import tempfile
import unittest
import sqlite3
from contextlib import closing
from collectors.domain_databases import bootstrap
from collectors.domain_ids import register
from collectors.domain_references import audit

class DomainReferencesTest(unittest.TestCase):
    def test_missing_and_wrong_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths=bootstrap(tmp)
            with closing(sqlite3.connect(paths['youtube'])) as conn:
                with conn:
                    conn.execute("INSERT INTO channels VALUES ('c','{}')")
                    conn.execute("INSERT INTO channel_artists VALUES ('c','a')")
            self.assertFalse(audit(paths)['ok'])
            with closing(sqlite3.connect(paths['system'])) as conn:
                with conn:
                    register(conn,'a','artist','person')
            self.assertTrue(audit(paths)['ok'])
            with closing(sqlite3.connect(paths['system'])) as conn:
                with conn:
                    conn.execute("UPDATE entity_ids SET kind='agency' WHERE id='a'")
            self.assertFalse(audit(paths)['ok'])
