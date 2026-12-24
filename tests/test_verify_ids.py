import sqlite3
import tempfile
import unittest
from pathlib import Path

from collectors.migrate_ids import migrate
from collectors.verify_ids import audit


class AuditTests(unittest.TestCase):
    def test_corruption_detected_even_with_valid_foreign_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'ledger.sqlite'
            seed = Path(tmp)/'seed.tsv'
            groups = [dict(id='team', gender='girl', members=[dict(id='one', name='A')])]
            migrate(groups, path, seed, initialize=True)
            self.assertEqual(audit(path, seed)['mapped'], 2)
            db = sqlite3.connect(path)
            with db:
                db.execute("UPDATE sonar_numbers SET last_number=2 WHERE prefix='u'")
            with self.assertRaises(ValueError):
                audit(path, seed)
            with db:
                db.execute("UPDATE sonar_numbers SET last_number=1 WHERE prefix='u'")
                db.execute("DELETE FROM sonar_legacy WHERE namespace='member'")
            db.close()
            with self.assertRaises(ValueError):
                audit(path, seed)
