import sqlite3
import unittest
from collectors.domain_databases import ID_SCHEMA
from collectors.domain_ids import register
from collectors.domain_collection import collect_candidate

class DomainCollectionTest(unittest.TestCase):
    def test_dispatch(self):
        conn=sqlite3.connect(':memory:')
        try:
            conn.executescript(ID_SCHEMA)
            register(conn,'v','youtube','video')
            result=collect_candidate(conn,{'youtube':lambda *args:{'status':'candidate','value':0,'evidence':['test']}},'v','youtube','views')
            self.assertTrue(result['publicationBlocked'])
            self.assertEqual(result['result']['value'],0)
            self.assertEqual(collect_candidate(conn,{},'v','youtube','views')['status'],'unsupported')
            with self.assertRaises(ValueError):collect_candidate(conn,{},'v','music','views')
            with self.assertRaises(ValueError):collect_candidate(conn,{'youtube':lambda *args:{'status':'candidate','value':0}},'v','youtube','views')
        finally:conn.close()
