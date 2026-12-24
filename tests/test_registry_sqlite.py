import json
from pathlib import Path
import tempfile
import sqlite3
import unittest

from collectors.registry_sqlite import connect, edit, export_dirty, get_group, initialize, lookup, delta_since, replay_delta, delete_field

SOURCE = {'sourceUrl': 'https://example.org/profile', 'sourceType': 'test',
          'checkedAt': '2026-12-21'}


class RegistrySqliteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.groups = self.root / 'groups'
        self.groups.mkdir()
        self.conn = connect(self.root / 'registry.sqlite')
        self.addCleanup(self.conn.close)
        for gid in ('one', 'two'):
            group = {'id': gid, 'name': gid, 'aliases': ['shared'], 'channels': [],
                     'members': [{'id': gid+'-member', 'groupId': gid, 'name': 'Same',
                                  'aliases': [], 'agencyHistory': [{'name':'Example'}]}],
                     'memberRoster': {'current':['Same'], 'former':[]},
                     'relatedMemberIds': [], 'customUnrecognized': {'keep': [1, None]}}
            (self.groups / (gid+'.json')).write_text(json.dumps(group), encoding='utf-8')

    def test_reimport_and_search_keep_original_ids(self):
        self.assertEqual(initialize(self.conn, self.groups), 2)
        self.assertEqual(initialize(self.conn, self.groups), 0)
        self.assertEqual(lookup(self.conn, ' SAME '), [('member','one-member'),('member','two-member')])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM registry_agencies').fetchone()[0], 2)
        for path in self.groups.glob('*.json'):
            self.assertEqual(get_group(self.conn, path.stem), json.loads(path.read_text()))

    def test_incremental_export_preserves_unrelated_bytes_and_mtime(self):
        initialize(self.conn, self.groups)
        other = self.groups / 'two.json'
        before = (other.read_bytes(), other.stat().st_mtime_ns)
        self.assertTrue(edit(self.conn, 'member', 'one-member', 'birthDate', '2000-01-01', SOURCE))
        self.assertFalse(edit(self.conn, 'member', 'one-member', 'birthDate', '2000-01-01', SOURCE))
        self.assertEqual(initialize(self.conn, self.groups), 0)
        self.assertEqual(export_dirty(self.conn, self.groups, lambda _: None), ['one'])
        self.assertEqual((other.read_bytes(), other.stat().st_mtime_ns), before)
        changed = json.loads((self.groups/'one.json').read_text())
        self.assertEqual(changed['members'][0]['birthDate'], '2000-01-01')
        self.assertEqual(changed['members'][0]['profileSources']['birthDate'], SOURCE)
        self.assertEqual(changed['customUnrecognized'], {'keep':[1,None]})
        self.assertEqual(export_dirty(self.conn, self.groups, lambda _: None), [])
        self.assertEqual(initialize(self.conn, self.groups), 0)

    def test_external_conflict_and_validation_do_not_write(self):
        initialize(self.conn, self.groups)
        edit(self.conn, 'group', 'one', 'debutDate', '2003-02-14', SOURCE)
        one = self.groups/'one.json'
        before = one.read_bytes()
        def reject(_):
            raise ValueError('validation failed')
        with self.assertRaisesRegex(ValueError, 'validation failed'):
            export_dirty(self.conn, self.groups, reject)
        self.assertEqual(one.read_bytes(), before)
        two = self.groups/'two.json'
        changed = json.loads(two.read_text())
        changed['name'] = 'external'
        two.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            export_dirty(self.conn, self.groups, lambda _: None)
        with self.assertRaisesRegex(ValueError, 'reconcile'):
            initialize(self.conn, self.groups)
        self.assertEqual(one.read_bytes(), before)

    def test_duplicate_member_id_rolls_back_initial_import(self):
        two = self.groups/'two.json'
        changed = json.loads(two.read_text())
        changed['members'][0]['id'] = 'one-member'
        two.write_text(json.dumps(changed))
        with self.assertRaises(sqlite3.IntegrityError):
            initialize(self.conn, self.groups)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM registry_groups').fetchone()[0], 0)

    def test_retries_after_interrupted_export(self):
        initialize(self.conn, self.groups)
        edit(self.conn, 'group', 'one', 'debutDate', '2003-02-14', SOURCE)
        path = self.groups/'one.json'
        path.write_text(json.dumps(get_group(self.conn, 'one')))
        before = path.stat().st_mtime_ns
        self.assertEqual(export_dirty(self.conn, self.groups, lambda _: None), [])
        self.assertEqual(before, path.stat().st_mtime_ns)
        self.assertEqual(initialize(self.conn, self.groups), 0)

    def test_identity_change_disallowed(self):
        initialize(self.conn, self.groups)
        with self.assertRaises(ValueError):
            edit(self.conn, 'member', 'one-member', 'id', 'two-member', SOURCE)

    def test_delta_replay_from_baseline_and_incremental_cursor(self):
        initialize(self.conn, self.groups)
        target = connect(self.root/'target.sqlite')
        self.addCleanup(target.close)
        initialize(target, self.groups)
        edit(self.conn, 'member', 'one-member', 'birthDate', '2000-01-01', SOURCE)
        self.assertFalse(edit(self.conn, 'member', 'one-member', 'birthDate', '2000-01-01', SOURCE))
        first = delta_since(self.conn)
        self.assertEqual(len(first['events']), 1)
        self.assertEqual(replay_delta(target, first), 1)
        self.assertEqual(replay_delta(target, first), 0)
        edit(self.conn, 'group', 'two', 'debutDate', '2003-02-14', SOURCE)
        second = delta_since(self.conn, after=1)
        self.assertEqual(len(second['events']), 1)
        self.assertEqual(replay_delta(target, second), 1)
        self.assertEqual(replay_delta(target, delta_since(self.conn)), 0)
        self.assertEqual(delta_since(target), delta_since(self.conn))
        for gid in ('one', 'two'):
            self.assertEqual(get_group(target, gid), get_group(self.conn, gid))

    def test_delta_gap_conflict_or_tampering_is_atomic(self):
        initialize(self.conn, self.groups)
        target = connect(self.root/'target.sqlite')
        self.addCleanup(target.close)
        initialize(target, self.groups)
        edit(self.conn, 'group', 'one', 'debutDate', '2003-02-14', SOURCE)
        edit(self.conn, 'member', 'two-member', 'birthDate', '2000-01-01', SOURCE)
        with self.assertRaises(ValueError):
            replay_delta(target, delta_since(self.conn, after=1))
        bad = delta_since(self.conn)
        bad['events'][1]['value'] = '1990-01-01'
        with self.assertRaises(ValueError):
            replay_delta(target, bad)
        self.assertNotIn('debutDate', get_group(target, 'one'))
        self.assertEqual(delta_since(target)['events'], [])
        edit(target, 'group', 'one', 'debutDate', '2004-01-01', SOURCE)
        with self.assertRaises(ValueError):
            replay_delta(target, delta_since(self.conn))
        self.assertEqual(get_group(target, 'one')['debutDate'], '2004-01-01')

    def test_delta_field_removal_and_audit(self):
        initialize(self.conn, self.groups)
        target = connect(self.root/'target.sqlite')
        self.addCleanup(target.close)
        initialize(target, self.groups)
        edit(self.conn, 'member', 'one-member', 'birthDate', '2000-01-01', SOURCE)
        self.assertTrue(delete_field(self.conn, 'member', 'one-member', 'birthDate', SOURCE))
        self.assertFalse(delete_field(self.conn, 'member', 'one-member', 'birthDate', SOURCE))
        delta = delta_since(self.conn)
        self.assertEqual(delta['events'][1]['operation'], 'remove-field')
        self.assertEqual(delta['events'][1]['old']['value'], '2000-01-01')
        self.assertEqual(replay_delta(target, delta), 2)
        self.assertNotIn('birthDate', get_group(target, 'one')['members'][0])

    def test_delta_rejects_different_initial_dataset(self):
        initialize(self.conn, self.groups)
        edit(self.conn, 'group', 'one', 'debutDate', '2003-02-14', SOURCE)
        path = self.groups/'two.json'
        changed = json.loads(path.read_text())
        changed['name'] = 'Different baseline'
        path.write_text(json.dumps(changed))
        target = connect(self.root/'target.sqlite')
        self.addCleanup(target.close)
        initialize(target, self.groups)
        with self.assertRaisesRegex(ValueError, 'baseline'):
            replay_delta(target, delta_since(self.conn))

    def test_delta_log_failure_rolls_back_metadata(self):
        initialize(self.conn, self.groups)
        self.conn.execute("""CREATE TRIGGER fail_delta BEFORE INSERT ON registry_delta
                             BEGIN SELECT RAISE(ABORT, 'test failed append'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            edit(self.conn, 'group', 'one', 'debutDate', '2003-02-14', SOURCE)
        self.assertNotIn('debutDate', get_group(self.conn, 'one'))
        self.assertEqual(delta_since(self.conn)['events'], [])
        self.assertEqual(self.conn.execute('SELECT sum(dirty) FROM registry_groups').fetchone()[0], 0)

    def test_repository_roundtrip(self):
        config = Path(__file__).resolve().parents[1] / 'config'
        if not (config/'groups').is_dir():
            self.skipTest('full registry checkout not available')
        from collectors.registry import load_bundles
        groups, _, _, _ = load_bundles(config)
        db = connect(self.root/'full.sqlite')
        self.addCleanup(db.close)
        self.assertEqual(initialize(db, config/'groups'), len(groups))
        self.assertEqual(initialize(db, config/'groups'), 0)
        for group in groups:
            self.assertEqual(get_group(db, group['id']), group)
        replica = connect(self.root/'full-replica.sqlite')
        self.addCleanup(replica.close)
        initialize(replica, config/'groups')
        gid = groups[0]['id']
        synthetic_for_test = '2000-01-01' if groups[0].get('debutDate') != '2000-01-01' else '2000-01-02'
        edit(db, 'group', gid, 'debutDate', synthetic_for_test, SOURCE)
        self.assertEqual(replay_delta(replica, delta_since(db)), 1)
        self.assertEqual(replay_delta(replica, delta_since(db)), 0)
        for group in groups:
            self.assertEqual(get_group(db, group['id']), get_group(replica, group['id']))


if __name__ == '__main__':
    unittest.main()


class ApprovedRegistrationTests(unittest.TestCase):
    setUp=RegistrySqliteTests.setUp
    def test_approved_date_delta_and_no_overwrite(self):
        from datetime import datetime,timezone
        from collectors.cross_evidence import add_evidence
        from collectors.verified_registration import register_date
        initialize(self.conn,self.groups)
        now=datetime.now(timezone.utc)
        with self.conn:
            for url in ('https://example.org/a','https://example.net/b'):
                add_evidence(self.conn,'one-member','birthDate','2000-01-01',url,now)
        self.assertTrue(register_date(self.conn,'member','one-member','birthDate','2000-01-01',now,'review-1'))
        self.assertFalse(register_date(self.conn,'member','one-member','birthDate','2000-01-01',now,'review-1'))
        self.assertEqual(len(delta_since(self.conn)['events']),1)
        self.assertEqual(get_group(self.conn,'one')['members'][0]['birthDate'],'2000-01-01')

    def test_approved_name_uses_structured_value(self):
        from datetime import datetime,timezone
        from collectors.cross_evidence import add_evidence
        from collectors.verified_registration import register_legal_name
        initialize(self.conn,self.groups)
        now=datetime.now(timezone.utc)
        with self.conn:
            for url in ('https://example.org/a','https://example.net/b'):
                add_evidence(self.conn,'one-member','legalNames','김예시',url,now)
        self.assertTrue(register_legal_name(self.conn,'one-member','김예시','ko',now,'review-2'))
        self.assertEqual(get_group(self.conn,'one')['members'][0]['legalNames'],{'ko':'김예시'})
        self.assertFalse(register_legal_name(self.conn,'one-member','김예시','ko',now,'review-2'))
        self.assertEqual(len(delta_since(self.conn)['events']),1)


class MembershipRegistrationTests(unittest.TestCase):
    setUp=RegistrySqliteTests.setUp
    def test_append_without_duplicate_person(self):
        from collectors.activity_registration import register_membership
        from collectors.activity_index import activities
        initialize(self.conn,self.groups)
        args=(self.conn,'one-member','two','current','Same','2020-01-01',None,SOURCE,'review-3')
        self.assertTrue(register_membership(*args))
        self.assertFalse(register_membership(*args))
        self.assertIn(('two','group','current'),activities(self.conn,'one-member'))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM registry_members').fetchone()[0],2)
        self.assertEqual(len(delta_since(self.conn)['events']),1)

    def test_close_existing_period(self):
        from collectors.activity_registration import register_membership,close_membership
        initialize(self.conn,self.groups)
        register_membership(self.conn,'one-member','two','current','Same','2020-01-01',None,SOURCE,'review-3')
        self.assertTrue(close_membership(self.conn,'one-member','two','2020-01-01','2022-01-01',SOURCE,'review-4'))
        self.assertFalse(close_membership(self.conn,'one-member','two','2020-01-01','2022-01-01',SOURCE,'review-4'))
        self.assertEqual(get_group(self.conn,'one')['members'][0]['membershipHistory'][0]['status'],'former')


class EngineCycleTests(unittest.TestCase):
    setUp=RegistrySqliteTests.setUp
    def test_bounded_cycle_preserves_registry(self):
        from datetime import datetime,timezone,timedelta
        from collectors.engine_cycle import run_cycle
        initialize(self.conn,self.groups)
        now=datetime.now(timezone.utc)
        calls=[]
        def collect(eid,fields):
            calls.append(eid)
            return 'candidate_only'
        providers=[{'id':'test','kind':'official','fields':{'birthDate','debutDate'},'collect':collect}]
        run_cycle(self.conn,providers,now,limit=1,initialize_schedule=True)
        result=run_cycle(self.conn,providers,now+timedelta(days=400),limit=1)
        self.assertLessEqual(sum(result['collection'].values()),1)
        self.assertTrue(result['publicationBlocked'])
        self.assertEqual(delta_since(self.conn)['events'],[])
