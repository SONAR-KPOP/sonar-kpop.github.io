import unittest
import sqlite3
from datetime import datetime, timezone, timedelta
from collectors.collection_core import SCHEMA, source_key, put, get, schedule, due_entities

class CollectionCoreTest(unittest.TestCase):
    def test_cache_and_schedule(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,12,22,tzinfo=timezone.utc)
            key=source_key('https://EXAMPLE.com/profile#bio')
            self.assertEqual(key,'https://example.com/profile')
            digest=put(db,'source',key,['A','B'],now,30)
            self.assertEqual(get(db,'source',key,now),(['A','B'],digest))
            self.assertIsNone(get(db,'source',key,now+timedelta(days=30)))
            for state in ('active','inactive','retired','deceased','disbanded','project_ended'):
                schedule(db,state,state,now)
            self.assertEqual(due_entities(db,now+timedelta(days=180)),['active','inactive'])

    def test_namuwiki_reuses_article(self):
        import io
        from collectors.namuwiki import NamuwikiClient
        calls=[]
        def opener(request,timeout):
            calls.append(request.full_url)
            return io.BytesIO(b'{"found":true,"title":"A","text":"profile"}')
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            first=NamuwikiClient('test',opener=opener,cache=db)
            second=NamuwikiClient('test',opener=opener,cache=db)
            self.assertEqual(first.article('A'),second.article('A'))
            self.assertEqual(len(calls),1)

    def test_singleflight_and_persistence(self):
        from collectors.collection_core import CachedSource
        from concurrent.futures import ThreadPoolExecutor
        from tempfile import TemporaryDirectory
        from pathlib import Path
        calls=[]
        def loader(url):
            calls.append(url)
            return {'html':'profile'}
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'cache.sqlite'
            cache=CachedSource(path)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results=list(pool.map(lambda _:cache.fetch('html','https://example.com/a',loader),range(8)))
            cache.close()
            cache=CachedSource(path)
            try:
                self.assertEqual(cache.fetch('html','https://example.com/a',loader),results[0])
                self.assertEqual(len(calls),1)
            finally:cache.close()


class LifecycleWatchTest(unittest.TestCase):
    def test_restart_and_annual_review(self):
        import sqlite3
        from datetime import datetime,timezone,timedelta
        from collectors.collection_core import SCHEMA,schedule,annual_review_due,observe_activity,due_entities
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            schedule(db,'g','disbanded',now)
            schedule(db,'p','deceased',now)
            self.assertEqual(annual_review_due(db,now+timedelta(days=365)),['g'])
            self.assertEqual(due_entities(db,now+timedelta(days=365)),[])
            self.assertFalse(observe_activity(db,'g','1','anniversary','https://example.com/a',now,True))
            self.assertFalse(observe_activity(db,'g','2','official_reunion','https://example.com/b',now))
            self.assertTrue(observe_activity(db,'g','2','official_reunion','https://example.com/b',now,True))
            self.assertFalse(observe_activity(db,'g','2','official_reunion','https://example.com/b',now,True))
            self.assertFalse(observe_activity(db,'p','3','official_reunion','https://example.com/c',now,True))
            self.assertEqual(due_entities(db,now+timedelta(days=30)),['g'])


class AdaptiveScheduleTest(unittest.TestCase):
    def test_feedback(self):
        from collectors.collection_core import record_collection_result
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            schedule(db,'a','active',now)
            schedule(db,'g','disbanded',now)
            self.assertEqual(record_collection_result(db,'a','unchanged',now)['intervalDays'],45)
            failed=record_collection_result(db,'a','failed',now)
            self.assertEqual(failed['intervalDays'],45)
            self.assertEqual(failed['unchangedCount'],1)
            self.assertEqual(failed['failureCount'],1)
            self.assertEqual(record_collection_result(db,'a','changed',now)['intervalDays'],7)
            self.assertIsNone(record_collection_result(db,'g','changed',now))
            for _ in range(10):last=record_collection_result(db,'a','unchanged',now)
            self.assertEqual(last['intervalDays'],90)


class FieldPolicyTest(unittest.TestCase):
    def test_verified_stable_fields_and_dynamic_fields(self):
        from collectors.collection_core import set_field_state,fields_to_collect
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            schedule(db,'p','active',now)
            set_field_state(db,'p','birthDate','verified',now)
            set_field_state(db,'p','legalNames','private',now)
            set_field_state(db,'p','agencyHistory','verified',now)
            fields=['birthDate','legalNames','agencyHistory','membershipHistory']
            self.assertEqual(fields_to_collect(db,'p',fields),['agencyHistory','membershipHistory'])
            self.assertIn('birthDate',fields_to_collect(db,'p',fields,['birthDate']))
            schedule(db,'p','deceased',now)
            self.assertEqual(fields_to_collect(db,'p',fields),[])


class PriorityQueueTest(unittest.TestCase):
    def test_priority_and_aging(self):
        from collectors.collection_core import request_collection,prioritized_due,acknowledge_priority
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            schedule(db,'old','active',now-timedelta(days=100))
            schedule(db,'new','new',now)
            schedule(db,'closed','disbanded',now)
            self.assertTrue(request_collection(db,'new','new',now))
            self.assertFalse(request_collection(db,'closed','new',now))
            rows=prioritized_due(db,now)
            self.assertEqual([r['entityId'] for r in rows],['old','new'])
            self.assertTrue(acknowledge_priority(db,'new',rows[1]['requestedAt']))
            self.assertEqual([r['entityId'] for r in prioritized_due(db,now)],['old'])


class CollectionBudgetTest(unittest.TestCase):
    def test_budget_and_reset(self):
        from collectors.collection_core import configure_budget,reserve_budget,BudgetExceeded
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            configure_budget(db,'youtube',101,'America/Los_Angeles')
            db.commit()
            self.assertEqual(reserve_budget(db,'youtube',now,100)['remaining'],1)
            with self.assertRaises(BudgetExceeded):reserve_budget(db,'youtube',now,2)
            self.assertEqual(reserve_budget(db,'youtube',now)['remaining'],0)
            self.assertEqual(reserve_budget(db,'youtube',now+timedelta(days=1))['remaining'],100)
            with self.assertRaises(BudgetExceeded):reserve_budget(db,'unknown',now)

    def test_cache_hit_does_not_consume_budget(self):
        from collectors.collection_core import CachedSource,configure_budget
        cache=CachedSource(':memory:')
        try:
            configure_budget(cache.conn,'test',1)
            cache.conn.commit()
            for _ in range(2):
                self.assertEqual(cache.fetch('test','https://example.com/a',lambda url:'ok',provider='test'),'ok')
            self.assertEqual(cache.conn.execute('SELECT used FROM collection_usage').fetchone()[0],1)
        finally:cache.close()


class BootstrapCollectionTest(unittest.TestCase):
    def test_preserves_schedule_and_conservative_evidence(self):
        from collectors.collection_bootstrap import bootstrap
        from collectors.activity_index import SCHEMA as INDEX_SCHEMA
        from collectors.projects import SCHEMA as PROJECT_SCHEMA
        import json
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA+INDEX_SCHEMA+PROJECT_SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            profile={'birthDate':'2000-01-01','legalNameStatus':'private','fieldEvidence':{'birthDate':[{'value':'2000-01-01','sourceUrl':'https://example.com','verificationStatus':'cross_checked'}]}}
            db.execute('INSERT INTO person_profiles VALUES (?,?,?,?)',('g','p','p',json.dumps(profile)))
            bootstrap(db,now)
            self.assertEqual(db.execute("SELECT status FROM collection_field_state WHERE entity_id='p' AND field='birthDate'").fetchone()[0],'verified')
            self.assertEqual(db.execute("SELECT status FROM collection_field_state WHERE entity_id='p' AND field='legalNames'").fetchone()[0],'private')
            before=db.execute('SELECT * FROM collection_schedule').fetchall()
            bootstrap(db,now+timedelta(days=1))
            self.assertEqual(before,db.execute('SELECT * FROM collection_schedule').fetchall())


class CollectionRunnerTest(unittest.TestCase):
    def test_runner_feedback_and_budget_deferral(self):
        from collectors.collection_runner import run_batch
        from collectors.collection_core import request_collection,set_field_state,BudgetExceeded,prioritized_due
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime(2026,1,1,tzinfo=timezone.utc)
            for eid in ('a','b','c'):
                schedule(db,eid,'active',now)
                request_collection(db,eid,'changed',now)
            set_field_state(db,'a','birthDate','verified',now)
            db.commit()
            def adapter(eid,fields):
                if eid=='a':
                    self.assertNotIn('birthDate',fields)
                    return 'unchanged'
                if eid=='b':raise BudgetExceeded('limit')
                return 'failed'
            rows=run_batch(db,adapter,now)
            self.assertEqual([r['result'] for r in rows],['unchanged','budget_deferred','failed'])
            self.assertEqual([r['entityId'] for r in prioritized_due(db,now)],['b'])


class NamuwikiAdapterTest(unittest.TestCase):
    def test_candidates_do_not_promote(self):
        import json
        from collectors.activity_index import SCHEMA as INDEX_SCHEMA
        from collectors.namuwiki_adapter import adapter
        from collectors.collection_runner import run_batch
        from collectors.collection_core import request_collection
        class Client:
            def article(self,title):return {'found':True,'title':title,'text':'본명: Test Name'}
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA+INDEX_SCHEMA)
            now=datetime.now(timezone.utc)
            db.execute('INSERT INTO person_profiles VALUES (?,?,?,?)',('g','p','p',json.dumps({'name':'Test'})))
            schedule(db,'p','active',now)
            request_collection(db,'p','missing',now)
            db.commit()
            self.assertEqual(run_batch(db,adapter(db,Client()),now)[0]['result'],'candidate_only')
            self.assertEqual(get(db,'namuwiki-candidates-v1','p',now)[0]['candidates'],{'legalName':'Test Name'})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM collection_feedback').fetchone()[0],0)


class SecondaryAdapterTest(unittest.TestCase):
    def test_group_page_reused_and_exact_birth_required(self):
        import json
        from collectors.activity_index import SCHEMA as INDEX_SCHEMA
        from collectors.karchives_adapter import collect_group
        from collectors.collection_core import CachedSource
        from unittest.mock import patch
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA+INDEX_SCHEMA)
            now=datetime.now(timezone.utc)
            db.execute('INSERT INTO group_entities VALUES (?,?)',('g',json.dumps({'name':'Test'})))
            for pid,birth in [('p','2000-01-01'),('q','2001-01-01')]:
                db.execute('INSERT INTO person_profiles VALUES (?,?,?,?)',('g',pid,pid,json.dumps({'name':'A','birthDate':birth})))
                db.execute('INSERT INTO activity_index VALUES (?,?,?,?,?,?)',('g',pid,'g','group','current','{}'))
            db.commit()
            cache=CachedSource(':memory:')
            try:
                calls=[]
                def loader(url):
                    calls.append(url)
                    return {'url':url,'html':'test'}
                with patch('collectors.karchives_adapter.profiles',return_value=[{'name':'Full Name','stage':'A','birthDate':'2000-01-01'}]) as parse:
                    for _ in range(2):
                        self.assertEqual([r['entityId'] for r in collect_group(db,cache,'g',now,loader=loader)],['p'])
                    self.assertEqual(parse.call_count,1)
                self.assertEqual(len(calls),1)
            finally:cache.close()


class CrossEvidenceTest(unittest.TestCase):
    def test_duplicate_mirror_and_conflict(self):
        from collectors.cross_evidence import add_evidence,evaluate
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime.now(timezone.utc)
            def add(url,key,value='Name'):
                add_evidence(db,'p','legalNames',value,url,now,independence_key=key)
            add('https://example.com/a','origin')
            add('https://example.com/b','other')
            add('https://mirror.example/a','origin')
            self.assertEqual(evaluate(db,'p','legalNames')['status'],'corroborated_candidate')
            # Two mirrors sharing one provenance alone are insufficient.
            db.execute("DELETE FROM verification_evidence WHERE source_url='https://example.com/b'")
            self.assertEqual(evaluate(db,'p','legalNames')['status'],'insufficient_evidence')
            add('https://independent.example/a','independent')
            self.assertEqual(evaluate(db,'p','legalNames')['status'],'corroborated_candidate')
            add('https://independent.example/a','independent','Different')
            self.assertEqual(evaluate(db,'p','legalNames')['status'],'conflict')


class AdaptiveReliabilityTest(unittest.TestCase):
    def test_independent_outcomes_and_deduplication(self):
        from collectors.source_reliability import record_outcome,reliability
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime.now(timezone.utc)
            for _ in range(10):
                record_outcome(db,'namu','birthDate','claim1',True,'owner-review-1',now)
            record_outcome(db,'namu','legalNames','claim2',False,'owner-review-2',now)
            self.assertEqual(reliability(db,'namu',source_kind='namuwiki')['evaluated'],2)
            self.assertGreater(reliability(db,'namu','birthDate','namuwiki')['score'],70)
            self.assertLess(reliability(db,'namu','legalNames','namuwiki')['score'],70)
            self.assertEqual(reliability(db,'namu','gender','namuwiki')['score'],70)


class RankedProviderTest(unittest.TestCase):
    def test_provider_order_and_single_call(self):
        from collectors.collection_runner import ranked_adapter
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            calls=[]
            def provider(id,kind):
                def collect(eid,fields):
                    calls.append((id,fields))
                    return 'candidate_only'
                return {'id':id,'kind':kind,'fields':{'birthDate','legalNames'},'collect':collect}
            adapter=ranked_adapter(db,[provider('k','karchives'),provider('n','namuwiki')])
            self.assertEqual(adapter('p',{'birthDate','legalNames'}),'candidate_only')
            self.assertEqual(calls,[('n',{'birthDate','legalNames'}),('k',{'birthDate','legalNames'})])


class ReviewImportTest(unittest.TestCase):
    def test_only_explicit_claim_adjudications(self):
        from collectors.reliability_import import import_reviews
        from collectors.source_reliability import reliability
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime.now(timezone.utc)
            row={'entityId':'p','field':'birthDate','claimValue':'2000-01-01','sourceUrl':'https://namu.wiki/w/A','reference':'owner-review-1','correct':True,'reviewStatus':'owner_adjudicated'}
            result=import_reviews(db,[row,row,{**row,'reviewStatus':'cross_checked'},{**row,'reference':row['sourceUrl']}],now)
            self.assertEqual(result,{'accepted':2,'skipped':2})
            self.assertEqual(reliability(db,'namu.wiki','birthDate','namuwiki')['evaluated'],1)


class CandidateEvidenceTest(unittest.TestCase):
    def test_protected_and_cross_source(self):
        from collectors.candidate_evidence import stage_candidate
        from collectors.collection_core import set_field_state
        with sqlite3.connect(':memory:') as db:
            db.executescript(SCHEMA)
            now=datetime.now(timezone.utc)
            set_field_state(db,'private','legalNames','private',now)
            self.assertIsNone(stage_candidate(db,'private','legalNames','Name','https://namu.wiki/w/A',now,'namuwiki'))
            self.assertEqual(stage_candidate(db,'p','legalNames','Name','https://namu.wiki/w/A',now,'namuwiki')['status'],'insufficient_evidence')
            self.assertEqual(stage_candidate(db,'p','legalNames','Name','https://karchives.com/a/',now,'secondary')['status'],'corroborated_candidate')


class LegacyEvidenceBootstrapTests(unittest.TestCase):
    def test_field_bound_source(self):
        from datetime import datetime,timezone
        from collectors.collection_bootstrap import field_status
        now=datetime.now(timezone.utc)
        source={'verificationStatus':'owner_confirmed','sourceUrl':'https://example.org/profile'}
        profile={'birthDate':'1995-01-01','profileSources':{'birthDate':source}}
        self.assertEqual(field_status(profile,'birthDate',now),'verified')
        source['value']='1996-01-01'
        self.assertEqual(field_status(profile,'birthDate',now),'unconfirmed')
        source.pop('value')
        source['verificationStatus']='candidate'
        self.assertEqual(field_status(profile,'birthDate',now),'unconfirmed')
