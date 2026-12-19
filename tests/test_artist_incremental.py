import unittest
from collectors.artist_incremental import index, plan

class ArtistIncrementalTests(unittest.TestCase):
    def test_change_plan(self):
        old = index([{"id":"a","name":"A"}, {"id":"b"}, {"id":"d"}])
        result = plan(old, [{"id":"a","name":"AA"}, {"id":"b"}, {"id":"c"}])
        self.assertEqual(result["added"], ["c"])
        self.assertEqual(result["changed"], ["a"])
        self.assertEqual(result["unchanged"], ["b"])
        self.assertEqual(result["missing_review"], ["d"])

    def test_order_and_replay(self):
        old = index([{"id":"a","name":"A"}])
        result = plan(old, [{"name":"A","id":"a"}])
        self.assertEqual(result["changed"], [])
        self.assertEqual(result["manifest"], old)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            index([{"id":"a"}, {"id":"a"}])
