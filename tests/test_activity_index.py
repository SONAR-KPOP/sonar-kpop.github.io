import unittest
from collectors.registry_sqlite import connect
from collectors.activity_index import index_bundle,find_people,activities

class ActivityIndexTest(unittest.TestCase):
    def test_link_and_update(self):
        db=connect(':memory:')
        try:
            g={'id':'g1','members':[{'id':'p1','name':'A','birthDate':'2000-01-01','membershipHistory':[{'groupId':'g2','status':'former'}]}]}
            index_bundle(db,g)
            index_bundle(db,{'id':'s1','artistType':'solo','reviewedMemberId':'p1','name':'Solo'})
            self.assertEqual(find_people(db,'a'),[('p1','2000-01-01')])
            self.assertEqual(find_people(db,'Solo'),[('p1',None)])
            self.assertEqual(activities(db,'p1'),[('g1','group','unknown'),('g2','group','former'),('s1','solo','unknown')])
            index_bundle(db,{'id':'g1','members':[]})
            self.assertEqual(activities(db,'p1'),[('s1','solo','unknown')])
        finally:db.close()

    def test_candidates_and_reverse_lookup(self):
        from collectors.activity_index import person_candidates,group_people,find_by_birth
        db=connect(':memory:')
        try:
            index_bundle(db,{'id':'g1','members':[{'id':'p1','name':'A','birthDate':'2000-01-01'},{'id':'p2','name':'A','birthDate':'2001-01-01'}]})
            rows=person_candidates(db,'A','2000-01-01')
            self.assertEqual([(r['personId'],r['status']) for r in rows],[('p1','date_match'),('p2','date_conflict')])
            self.assertEqual(find_by_birth(db,'2000-01-01'),['p1'])
            self.assertEqual(group_people(db,'g1'),[('p1','unknown'),('p2','unknown')])
        finally:db.close()

    def test_entity_projection_preserves_legacy_profiles(self):
        from collectors.activity_index import person_profiles,group_entity
        db=connect(':memory:')
        try:
            index_bundle(db,{'id':'g1','name':'Group','members':[{'id':'p1','name':'A'}]})
            index_bundle(db,{'id':'s1','artistType':'solo','reviewedMemberId':'p1','name':'Solo'})
            self.assertEqual([r['legacyId'] for r in person_profiles(db,'p1')],['p1','s1'])
            self.assertEqual(group_entity(db,'g1')['name'],'Group')
            self.assertIsNone(group_entity(db,'s1'))
            index_bundle(db,{'id':'g1','name':'Group','members':[]})
            self.assertEqual([r['legacyId'] for r in person_profiles(db,'p1')],['s1'])
        finally:db.close()

    def test_public_legal_names_and_privacy(self):
        db=connect(':memory:')
        try:
            index_bundle(db,{'id':'g1','members':[{'id':'p1','name':'A','legalNames':{'ko':'김예찬'}},{'id':'p2','name':'B','legalNames':{'ko':'비밀이름'},'legalNameStatus':'private'}]})
            self.assertEqual(find_people(db,'김예찬'),[('p1',None)])
            self.assertEqual(find_people(db,'비밀이름'),[])
        finally:db.close()
