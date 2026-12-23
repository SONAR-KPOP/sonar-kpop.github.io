import sqlite3
import unittest
from collectors.music_migration import migrate
class MusicMigrationTest(unittest.TestCase):
    def test_repeat(self):
        conn=sqlite3.connect(':memory:')
        try:
            seed={'coverage':{},'sources':[],'artists':[]}
            self.assertEqual(migrate(conn,seed,set()),migrate(conn,seed,set()))
        finally:conn.close()
