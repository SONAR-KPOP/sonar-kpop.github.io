import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from collectors import profile_enrichment as pe
from collectors.profile_validation import Validator, member_conflict


def page(birth='1995-04-15', group='Apink'):
    return f'<table><tr><td>출생</td><td>{birth}</td></tr><tr><td>소속 그룹</td><td>{group}</td></tr></table>'


class ProfileValidationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root/'cache.sqlite'
        self.artist = dict(id='solo', name='남주', artistType='solo',
                           relatedGroupIds=['team'], relatedMemberIds=['person'])
        self.member = dict(id='person', name='남주', birthDate='1995-04-15')
        self.team = dict(id='team', name='Apink', members=[self.member])

    def check(self, docs):
        with Validator(self.db, [self.artist, self.team]) as v:
            return v.select(self.artist, docs, list(docs))

    def test_known_wrong_pages_are_rejected_even_when_previously_saved(self):
        for key, title in [('kim-nam-joo','김남주'),('jia','지아'),('nicole','니콜(iii)'),('youra','유라')]:
            self.artist.update(id=key, sourceDocuments=[pe.source(title,'today')['sourceUrl']])
            result = self.check({title:page()})
            self.assertEqual(result['decision'],'NIL')
            self.assertEqual(result['candidates'][0]['reason'],'rejected-source')

    def test_negative_cache_is_invalidated_and_old_decision_cannot_return(self):
        bad = {'남주': page('1971-05-10')}
        self.assertEqual(self.check(bad)['decision'], 'NIL')
        self.assertTrue(self.check(bad)['candidates'][0]['cached'])
        good = {'남주': page()}
        self.assertEqual(self.check(good)['decision'], 'MATCH')
        self.assertTrue(self.check(good)['candidates'][0]['cached'])
        self.member['birthDate']='2001-01-01'
        updated = self.check(good)
        self.assertFalse(updated['candidates'][0]['cached'])
        self.assertEqual(updated['decision'],'NIL')
        self.assertEqual(self.check({})['decision'],'UNKNOWN')

    def test_uncertain_multiple_and_shared_sources(self):
        self.assertEqual(self.check({'남주':page(group='')})['decision'],'REVIEW')
        self.assertEqual(self.check({'남주':page(),'남주(Apink)':page()})['decision'],'REVIEW')
        self.member['profileSources']={'birthDate':pe.source('남주','today')}
        self.assertEqual(self.check({'남주':page(group='')})['decision'],'REVIEW')
        self.assertEqual(self.check({'남주':page(group='NotApink')})['decision'],'REVIEW')
        self.assertEqual(self.check({'남주':page(group='Apink')})['decision'],'MATCH')

    def test_block_inconsistent_member_link(self):
        self.assertTrue(member_conflict(self.member, {'birthDate':'1990-01-01'}))
        self.assertFalse(member_conflict(self.member, {'birthDate':'1995'}))

    def test_enrichment_only_applies_safe_candidate(self):
        self.artist.update(id='kim-nam-joo', name='김남주', aliases=[], sourceDocuments=[pe.source('김남주','today')['sourceUrl']])
        self.team.update(aliases=[])
        db = sqlite3.connect(self.root/'source.sqlite')
        db.execute('CREATE TABLE docs(title TEXT PRIMARY KEY, md BLOB)')
        for title, body in [('김남주',page('1971-05-10','')), ('김남주(Apink)',page())]:
            db.execute('INSERT INTO docs VALUES (?,?)',(title,zlib.compress(body.encode())))
        db.commit()
        db.close()
        with patch('collectors.registry.load_bundles',return_value=([self.artist, self.team],[],{},{})), patch('collectors.registry.validate'):
            report=pe.enrich(self.root,self.root/'source.sqlite',self.root/'out.json',validation_db=self.db)
        self.assertEqual(report['artists']['kim-nam-joo']['documentTitle'],'김남주(Apink)')
        self.assertEqual(self.artist['personProfile']['birthDate'],'1995-04-15')

    def test_prior_source_audit_without_cached_documents(self):
        self.artist.update(id='youra', name='유라', relatedMemberIds=[], relatedGroupIds=[],
                           personProfile={'birthDate':'1992-11-06',
                                          'profileSources':{'birthDate':pe.source('유라','today')}})
        result = self.check({})
        self.assertEqual(result['suspectFields'], ['personProfile.birthDate'])
        self.assertEqual(result['decision'], 'UNKNOWN')

    def test_competing_artist_invalidates_prior_match(self):
        docs = {'남주':page()}
        self.assertEqual(self.check(docs)['decision'], 'MATCH')
        with Validator(self.db,[self.team,self.artist,dict(self.artist,id='second')]) as v:
            result = v.select(self.artist, docs, docs)
            self.assertEqual(result['decision'],'REVIEW')
            self.assertEqual(v.stats['evidenceHits'],1)

    def test_rejected_solo_document_can_be_valid_for_another_person(self):
        self.artist.update(id='youra', name='유라')
        self.assertEqual(self.check({'유라':page()})['decision'], 'NIL')
        self.artist['id']='different'
        self.assertEqual(self.check({'유라':page()})['decision'], 'MATCH')

    def test_new_candidate_reopens_cached_approval(self):
        self.assertEqual(self.check({'남주':page()})['decision'],'MATCH')
        result=self.check({'남주':page(),'남주(가수)':page()})
        self.assertEqual(result['decision'],'REVIEW')
        self.assertEqual(sum(c['cached'] for c in result['candidates']),1)
