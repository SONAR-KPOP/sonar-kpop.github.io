import unittest
import sqlite3
from collectors.domain_databases import ID_SCHEMA
from collectors.domain_ids import register,require

class DomainIdsTest(unittest.TestCase):
    def test_identity(self):
        conn=sqlite3.connect(':memory:')
        try:
            conn.executescript(ID_SCHEMA)
            self.assertTrue(register(conn,'person-a','artist','person'))
            self.assertFalse(register(conn,'person-a','artist','person'))
            self.assertEqual(require(conn,'person-a','artist'),('artist','person'))
            with self.assertRaises(ValueError):register(conn,'person-a','project','project')
            with self.assertRaises(ValueError):require(conn,'person-a','music')
            with self.assertRaises(ValueError):require(conn,'missing','artist')
        finally:conn.close()
