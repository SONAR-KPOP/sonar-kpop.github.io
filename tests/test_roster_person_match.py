import unittest
from collectors.roster_person_match import reconcile
class MatchTests(unittest.TestCase):
    def test_names_are_candidates_only(self):
        groups=[dict(groupId='g',memberNameCandidates=['A','B','C'],rosterEvidence=[])]
        def p(k,n): return dict(key=k,personKey=k,groupId='other',stage=n,birthDate=None,career=[],_stage={n.lower()},_legal=set())
        result=reconcile(groups,[p('1','A'),p('2','B'),p('3','B')],{'g'})
        self.assertEqual(result['summary'],{'single_name_candidate':1,'ambiguous_name_candidates':1,'no_name_match':1})

    def test_sql_parity(self):
        from collectors.roster_person_match import reconcile_sql
        groups=[dict(groupId='g',memberNameCandidates=['A','B','C'],rosterEvidence=[])]
        people=[dict(key=k,personKey=pid,groupId='other',stage=n,birthDate=None,career=[],_stage={n.lower()},_legal={alias}) for k,pid,n,alias in [('1','p1','A','b'),('2','p1','B','a'),('3','p2','B','b')]]
        self.assertEqual(reconcile_sql(groups,people,{'g'}),reconcile(groups,people,{'g'}))

    def test_partial_roster_remains_pending(self):
        from collectors.roster_person_match import pending_groups
        queue=[dict(groupId='g',memberNameCandidates=['A','B','C'],rosterEvidence=[])]
        bundles=[dict(id='g',members=[dict(id='p1',name='A')]),dict(id='other',members=[dict(id='p2',name='B',membershipHistory=[dict(groupId='g')])])]
        self.assertEqual(pending_groups(queue,bundles)[0]['memberNameCandidates'],['C'])
        self.assertEqual(pending_groups(queue,[]),[])
