import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from collectors import namuwiki_register as register
from collectors import profile_enrichment as profiles


class CollectionIndexes(unittest.TestCase):
    def test_membership_collisions_and_incremental_update(self):
        index = register.PersonIndex()
        person = dict(id='a', name='May', groupId='one', aliases=['메이'])
        index.add(person)
        index.add(dict(person, id='b', groupId='two'))
        self.assertEqual(index.lookup({'one'}, {'may'}), {'a'})
        person.update(membershipHistory=[{'groupId': 'two'}], aliases=['메이', 'M AY'])
        index.add(person)
        self.assertEqual(index.lookup({'two'}, {'메이'}), {'a', 'b'})
        self.assertEqual(index.lookup({'three'}, {'may'}), set())

    def test_candidate_documents_only_and_precedence(self):
        artist = dict(id='a', name='May', aliases=['M'], artistType='solo',
                      sourceDocuments=[register.ref('Original')])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cache.db'
            db = sqlite3.connect(path)
            db.execute('create table docs(title text primary key, md blob)')
            for title in ('Original', 'M AY', 'May(가수)', 'May(배우)', 'M'):
                db.execute('insert into docs values(?,?)', (title, zlib.compress(b'profile')))
            db.execute("insert into docs values('irrelevant',X'00')")
            db.commit()
            db.close()
            docs, index, count = profiles.profile_candidates_from_cache(path, [artist])
        self.assertEqual((count, len(docs)), (6, 5))
        with patch.object(profiles, 'usable_profile', return_value=True):
            def match():
                return profiles.match_document(artist, docs, index, {'may': {'a'}, 'm': {'a'}})
            self.assertEqual(match()[0], 'Original')
            artist['sourceDocuments'] = []
            self.assertEqual(match(), (None, 'ambiguous_alias_documents'))
            artist['aliases'] = []
            self.assertEqual(match()[0], 'M AY')
            self.assertEqual(profiles.match_document(artist, docs, index, {'may': {'a','b'}})[0], None)

    def test_list_cycle_and_in_run_alias_reuse(self):
        from unittest.mock import Mock
        documents = Mock()
        documents.get.side_effect = lambda title: 'text' if title in {
            '걸그룹/목록', '걸그룹/목록/1', 'Example', 'Artist(가수)'} else None
        entries = [
            dict(name='Artist', documentTitle='Artist(가수)', status='current'),
            dict(name='활동명', status='current'),
        ]
        documents.structured.side_effect = lambda title, text, kind, *args: (
            {'profile': {}, 'roster': entries} if kind == 'group' else {'nameKo': '활동명'})
        targets = {'source': {'dumpDate': '2026-08-29'}, 'groups': []}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch('collectors.registry.load_bundles', return_value=([], {}, {}, {})),
            patch('collectors.registry.validate'),
            patch('collectors.dump_markdown.document_links',
                  return_value=['걸그룹/목록', '걸그룹/목록/1', '걸그룹/목록/1']),
            patch.object(register, 'listed_groups', return_value=[{'title': 'Example'}]),
            patch.object(register, 'profile_candidates', return_value={}),
        ):
            report = register.firstline(tmp, targets, documents, Path(tmp) / 'report.json')
        self.assertEqual(sum(call.args == ('걸그룹/목록/1',) for call in documents.get.call_args_list), 1)
        self.assertEqual(len(report['newGroupIds']), 1)
        self.assertEqual(len(report['newMemberIds']), 1)
        self.assertEqual(report['members']['Artist(가수)']['memberId'], report['newMemberIds'][0])
