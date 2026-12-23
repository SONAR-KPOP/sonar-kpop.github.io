import unittest
from collectors.registry_sqlite import connect
from collectors.activity_index import index_bundle
from collectors.dirty_queue import enqueue,pending,acknowledge,dependencies

class DirtyQueueTest(unittest.TestCase):
    def test_revision_and_dependencies(self):
        db=connect(':memory:')
        try:
            index_bundle(db,{'id':'g1','members':[{'id':'p1','name':'A','membershipHistory':[{'groupId':'g2'}]}]})
            self.assertEqual(dependencies(db,'g1'),{('person','p1'),('group','g1'),('group','g2')})
            enqueue(db,'person','p1',1)
            enqueue(db,'person','p1',2)
            self.assertFalse(acknowledge(db,'person','p1',1))
            self.assertEqual(pending(db),[('person','p1',2)])
            self.assertTrue(acknowledge(db,'person','p1',2))
            self.assertEqual(pending(db),[])
        finally:db.close()

    def test_process_retains_failures(self):
        from collectors.dirty_verification import process
        db=connect(':memory:')
        try:
            with db:
                index_bundle(db,{'id':'g1','members':[{'id':'p1','name':'A'}]})
                enqueue(db,'person','p1',1)
                enqueue(db,'person','missing',1)
                enqueue(db,'group','g1',1)
            result=process(db)
            self.assertEqual(result['checked'],3)
            self.assertEqual(result['cleared'],2)
            self.assertEqual(pending(db),[('person','missing',1)])
        finally:db.close()
