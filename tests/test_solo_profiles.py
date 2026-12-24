import copy
import unittest
from collectors.solo_profiles import inherit_solo_profiles, audit

class SoloProfileTests(unittest.TestCase):
    def fixture(self):
        m={'id':'member1','legalNames':{'ko':'예시'},'legalNameStatus':'confirmed','birthDate':'2000-01-01','birthDatePrecision':'day','profileSources':{k:{'sourceUrl':'https://example.org/profile'} for k in ('legalNames','birthDate','birthDatePrecision')}}
        s={'id':'solo1','name':'Solo','artistType':'solo','relatedMemberIds':['member1']}
        return [{'members':[m]},s]
    def test_fill_from_exact_link_without_mutating_member(self):
        data=self.fixture(); original=copy.deepcopy(data[0])
        inherit_solo_profiles(data)
        self.assertEqual(data[0],original)
        self.assertEqual(data[1]['personProfile']['legalNames'],{'ko':'예시'})
        self.assertEqual(data[1]['personProfile']['birthDate'],'2000-01-01')
        self.assertEqual(data[1]['personProfile']['profileSources']['birthDate']['inheritedFromMemberId'],'member1')
        self.assertEqual(audit({'groups':data})['nameResolved'],1)
    def test_conflict_ambiguity_and_privacy_do_not_copy(self):
        for changes in ({'personProfile':{'birthDate':'2001-01-01'}},{'relatedMemberIds':['member1','member2']},{'personProfile':{'legalNameStatus':'private'}}):
            data=self.fixture(); data[1].update(changes); inherit_solo_profiles(data)
            self.assertNotIn('legalNames',data[1].get('personProfile',{}))
    def test_preserves_existing_and_member_private(self):
        data=self.fixture(); data[0]['members'][0]['legalNameStatus']='private'
        data[1]['personProfile']={'birthDate':'2000-01-01','legalNames':{'ko':'기존'}}
        inherit_solo_profiles(data)
        self.assertEqual(data[1]['personProfile']['legalNames'],{'ko':'기존'})
        data[1]['personProfile'].pop('legalNames')
        inherit_solo_profiles(data)
        self.assertNotIn('legalNames',data[1]['personProfile'])
    def test_unproven_field_is_not_inherited(self):
        data=self.fixture(); data[0]['members'][0]['profileSources']={}
        inherit_solo_profiles(data)
        self.assertEqual(data[1]['personProfile'],{})

if __name__=='__main__': unittest.main()
