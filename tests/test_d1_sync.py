import unittest
from unittest.mock import patch
from collectors.d1_sync import prepare_batch,verify_remote_batch
from collectors.registry_sqlite import fingerprint

class D1SyncTest(unittest.TestCase):
    def test_batch_and_conflict(self):
        raw={'seq':1,'previous':'base','kind':'member'}
        event={**raw,'hash':fingerprint(raw)}
        doc={'baseline':'base','anchor':'base','events':[event]}
        with patch('collectors.d1_sync.delta_since',return_value=doc):
            batch=prepare_batch(None,0,'base','base')
            self.assertEqual(batch['revision'],1)
            self.assertEqual(verify_remote_batch(batch,[{'revision':1,'digest':event['hash']}]),(1,event['hash']))
            with self.assertRaises(ValueError):verify_remote_batch(batch,[{'revision':1,'digest':'wrong'}])
            with self.assertRaises(ValueError):prepare_batch(None,0,'wrong','base')

    def test_bounded_query(self):
        raw={'seq':1,'previous':'base','kind':'member'}
        event={**raw,'hash':fingerprint(raw)}
        doc={'baseline':'base','anchor':'base','events':[event,{'seq':2}]}
        with patch('collectors.d1_sync.delta_since',return_value=doc) as query:
            batch=prepare_batch(None,0,'base','base',1)
            query.assert_called_once_with(None,0,2)
            self.assertTrue(batch['hasMore'])
            self.assertEqual(len(batch['events']),1)
