import tempfile
import unittest
import sqlite3
from contextlib import closing
from collectors.domain_databases import bootstrap

class DomainDatabaseTest(unittest.TestCase):
    def test_independent_files(self):
        with tempfile.TemporaryDirectory() as directory:
            paths=bootstrap(directory)
            self.assertEqual(set(paths),{'artist','project','music','youtube','system'})
            for domain,table in [('artist','registry_groups'),('project','projects'),('music','songs'),('youtube','videos'),('system','entity_ids')]:
                with closing(sqlite3.connect(paths[domain])) as conn:
                    self.assertIsNotNone(conn.execute("SELECT name FROM sqlite_master WHERE name=?",(table,)).fetchone())
                    self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(bootstrap(directory),paths)

    def test_metadata_migration(self):
        from pathlib import Path
        from collectors.registry_sqlite import connect
        from collectors.domain_databases import migrate_metadata
        with tempfile.TemporaryDirectory() as directory:
            legacy=Path(directory)/'legacy.sqlite'
            with closing(connect(legacy)) as conn:
                with conn:
                    conn.execute("INSERT INTO collection_schedule VALUES ('test','active',NULL,30)")
            dest=Path(directory)/'split'
            report=migrate_metadata(legacy,dest)
            self.assertGreater(report['project']['projects'],0)
            self.assertEqual(report['system']['collection_schedule'],1)
            self.assertEqual(migrate_metadata(legacy,dest),report)
            with closing(sqlite3.connect(legacy)) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM collection_schedule').fetchone()[0],1)
