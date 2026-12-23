import unittest
from collectors.member_roster import reconcile

class CrossGroupRosterTest(unittest.TestCase):
    def test_external_candidate_not_duplicated(self):
        groups=[{'id':'g1','members':[{'id':'p1','groupId':'g1','name':'A'}]},
                {'id':'g2','members':[],'memberRoster':{'current':['A'],'evidenceUrl':'https://example.com/roster'}}]
        updated,report=reconcile(groups)
        self.assertEqual(updated[1]['members'],[])
        self.assertEqual(report['review'][0]['reason'],'existing-external-person-candidate')
        self.assertEqual(report['review'][0]['identity']['memberIds'],['p1'])

    def test_canonical_source_links_existing_person(self):
        url='https://example.com/person/a'
        groups=[{'id':'g1','members':[{'id':'p1','groupId':'g1','name':'A','canonicalSourceUrl':url}]},
                {'id':'g2','members':[],'memberRoster':{'current':[{'name':'A','canonicalSourceUrl':url}],'evidenceUrl':'https://example.com/roster'}}]
        updated,report=reconcile(groups)
        self.assertEqual(updated[1]['members'],[])
        self.assertEqual(report['review'],[])
        self.assertEqual(updated[0]['members'][0]['membershipHistory'][0]['groupId'],'g2')
