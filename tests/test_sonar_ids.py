import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from collectors.sonar_ids import RegistryIds, parse_id, prefix


class SonarIdsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'ids.sqlite'
        self.ids = RegistryIds(self.path)

    def test_formats(self):
        for virtual in (False, True):
            for kind, codes in [('person', 'mfu'), ('group', 'mfcu')]:
                for code in codes:
                    p = prefix(kind, code, virtual)
                    expected = ('v' if virtual else '') + ('g' if kind == 'group' else '') + code
                    self.assertEqual(p, expected)
                    self.assertEqual(parse_id(p + '00000001'), (p, 1))
        for bad in ('c00000001', 'fg00000001', 'gvf00000001', 'm00000000',
                    'u1', 'f１２３４５６７８', 'gf123456789', 'F00000001', ' vf00000001'):
            with self.assertRaises(ValueError):
                parse_id(bad)
        for args in [('person','c',False), ('group','',False), ('person','f','false')]:
            with self.assertRaises(ValueError):
                prefix(*args)

    def test_legacy_and_virtual_separation(self):
        group = self.ids.artist(dict(id='team', gender='girl'), virtual=False)
        self.assertEqual(group.sonar_id, 'gf00000001')
        self.assertEqual(self.ids.artist(dict(id='duo', gender='mixed', artistType='duo'),
                                         virtual=True).sonar_id, 'vgc00000001')
        member = self.ids.member('team', gender='f', virtual=False)
        avatar = self.ids.member('avatar', gender='f', virtual=True)
        self.assertEqual(avatar.sonar_id, 'vf00000001')
        self.assertEqual(len({group.uid, member.uid, avatar.uid}), 3)
        solo = dict(id='career', artistType='solo', gender='girl', relatedMemberIds=['team'])
        self.assertEqual(self.ids.artist(solo, virtual=False), member)
        self.assertEqual(self.ids.lookup('artist', 'career'), member)
        with self.assertRaises(ValueError):
            self.ids.artist(dict(solo, relatedMemberIds=['avatar']), virtual=False)
        with self.assertRaises(ValueError):
            self.ids.artist(dict(solo, relatedMemberIds=['team', 'avatar']), virtual=False)

    def test_unknown_confirmation_and_replay(self):
        first = self.ids.member('old', virtual=False)
        self.assertEqual(first.sonar_id, 'u00000001')
        confirmed = self.ids.member('old', gender='m', virtual=False)
        self.assertEqual(confirmed.sonar_id, 'm00000001')
        self.assertEqual(confirmed.uid, first.uid)
        self.assertEqual(self.ids.resolve(first.sonar_id), confirmed)
        self.assertEqual(RegistryIds(self.path).member('old', virtual=False), confirmed)
        for change in [dict(gender='f', virtual=False), dict(gender='m', virtual=True)]:
            with self.assertRaises(ValueError):
                self.ids.member('old', **change)
        self.assertEqual(self.ids.member('other', virtual=False).sonar_id, 'u00000002')

    def test_parallel_retries(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            rows = list(pool.map(lambda i: self.ids.member(str(i % 20), virtual=False), range(60)))
        self.assertEqual(len({r.uid for r in rows}), 20)
        self.assertEqual(len({r.sonar_id for r in rows}), 20)

    def test_link_order_and_rollback(self):
        solo = dict(id='solo', artistType='solo', gender='boy', relatedMemberIds=['one'])
        ref = self.ids.artist(solo, virtual=False)
        self.assertEqual(self.ids.member('one', virtual=False), ref)
        other = self.ids.member('two', virtual=False)
        with self.assertRaises(ValueError):
            self.ids.artist(dict(solo, relatedMemberIds=['two']), virtual=False)
        self.assertEqual(self.ids.lookup('member', 'two'), other)
        self.assertEqual(self.ids.lookup('artist', 'solo'), ref)
        with self.assertRaises(ValueError):
            self.ids.artist(dict(solo, relatedMemberIds=['unseen']), virtual=False)
        self.assertIsNone(self.ids.lookup('member', 'unseen'))

    def test_exhaustion_does_not_wrap(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO sonar_numbers VALUES ('f',99999998)")
        self.assertEqual(self.ids.member('last', gender='f', virtual=False).sonar_id, 'f99999999')
        with self.assertRaises(OverflowError):
            self.ids.member('overflow', gender='f', virtual=False)
        self.assertIsNone(self.ids.lookup('member', 'overflow'))
