import tempfile
import unittest
from pathlib import Path

from collectors.migrate_ids import plan, migrate
from collectors.sonar_ids import RegistryIds


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.group = dict(id='team', gender='girl', members=[
            dict(id='one', name='A', birthDate='2000-01-01'),
            dict(id='two', name='A', birthDate='2000-01-01')])
        self.solo = dict(id='solo', name='A', gender='girl', artistType='solo',
                         relatedMemberIds=['one'], members=[])

    def test_conflicts_are_held(self):
        for fields in [dict(relatedMemberIds=['one','two']),
                       dict(personProfile={'birthDate':'1999-01-01'})]:
            rows, review = plan([self.group, dict(self.solo, **fields)])
            self.assertIn('solo', review['held'])
            self.assertNotIn(('artist','solo'), rows)
            self.assertTrue(review['possibleDuplicates'])

    def test_replay_and_legacy_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'ledger.sqlite'
            seed = Path(tmp)/'seed.tsv'
            bundles = [self.group, self.solo]
            migrate(bundles, path, seed, initialize=True)
            ids = RegistryIds(path)
            first = ids.lookup('artist','solo')
            self.assertEqual(first, ids.lookup('member','one'))
            self.assertNotEqual(first, ids.lookup('member','two'))
            self.assertTrue(ids.lookup('member','two').sonar_id.startswith('u'))
            copy = Path(tmp)/'copy.sqlite'
            migrate(bundles[::-1], copy, seed)
            self.assertEqual(first, RegistryIds(copy).lookup('artist','solo'))
            self.assertRaises(FileExistsError, migrate, bundles, path, seed)
            seed.write_text(seed.read_text().replace('gf00000001', 'gm00000001'))
            bad = Path(tmp)/'bad.sqlite'
            with self.assertRaises(ValueError):
                migrate(bundles, bad, seed)
            self.assertFalse(bad.exists())

    def test_snapshot_replay(self):
        from collectors.registry import load_bundles
        from collectors.migrate_ids import SEED
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'restored.sqlite'
            # Exclude new discoveries from the historical bootstrap test.
            import csv
            with SEED.open(encoding='utf8') as f:
                seed = list(csv.reader(f, delimiter='\t'))
            keys = {(ns, key) for ns, key, *_ in seed}
            artists = {key for ns,key in keys if ns == 'artist'}
            import json
            held = json.loads((SEED.parent.parent / "reports/id-migration.json").read_text(encoding="utf8"))["held"]
            # Two historical held cases now have sourced member birth dates.
            # Same candidate IDs and multiple-link hold must remain unchanged.
            held['heejin']['memberDates'][1] = '2000-10-19'
            held['hyuna']['memberDates'][0] = '1992-06-06'
            artists.update(held)
            artists.update(row[4] for row in seed if row[4] != '-')
            groups = [g for g in load_bundles(include_retired=True)[0] if g['id'] in artists]
            for g in groups:
                g['members'] = [m for m in g['members'] if ('member', m['id']) in keys]
            report = migrate(groups, path, SEED)
            from collectors.verify_ids import audit
            self.assertEqual(audit(path)["mapped"], report["summary"]["mapped"])
            self.assertEqual(report['held'], held)
            summary = report['summary']
            self.assertEqual(summary['mapped'] + summary['held'],
                             sum(1 + len(g['members']) for g in groups))
            ids = RegistryIds(path)
            for ns, key, code in [('artist','rescene','gf'), ('member','rescene-may','f'),
                                  ('artist','irion','vgf')]:
                self.assertTrue(ids.lookup(ns,key).sonar_id.startswith(code))
            for key in report['held']:
                self.assertIsNone(ids.lookup('artist',key))
