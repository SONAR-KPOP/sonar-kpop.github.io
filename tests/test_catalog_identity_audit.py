import unittest
from collectors.catalog_identity_audit import variants, records, candidates, group_coverage, missing_native
class CatalogIdentityAuditTests(unittest.TestCase):
    def test_multiscript(self):
        self.assertEqual(variants('カナ'),variants('かな'))
        self.assertTrue(variants('Yáng Wǎnlín') & variants('Yang Wanlin'))
        self.assertTrue(variants('Kana Itakura') & variants('Itakura Kana'))
        self.assertNotEqual(variants('板倉可奈'),variants('林愛結'))
    def test_group_link_not_missing(self):
        g=[{'id':'a','name':'A','members':[{'id':'m','name':'A'}]},{'id':'b','name':'B','members':[],'relatedMemberIds':['m']}]
        self.assertEqual(group_coverage(g)[1]['categoryReason'],'linked_only')
    def test_roster_recovery_categories(self):
        groups=[
            {'id':'a','name':'A','members':[{'id':'m','name':'A','membershipHistory':[{'groupId':'b'}]}]},
            {'id':'b','name':'B'},
            {'id':'c','name':'C','memberRoster':{'current':['Unknown']}},
            {'id':'d','name':'D'},
            {'id':'e','name':'E','relatedMemberIds':['m'],'memberRoster':{'current':['Unknown']}},
        ]
        self.assertEqual({x['id']:x['categoryReason'] for x in group_coverage(groups)},
                         {'a':'roster_derivable','b':'linked_only','c':'pending_identity','d':'no_member_record','e':'roster_gap'})
    def test_no_merge_and_private_mask(self):
        def g(gid,name,legal,dob,private=False):
            return {'id':gid,'name':gid,'members':[{'id':gid+'-m','name':name,'legalNames':{'ko':legal},'birthDate':dob,'legalNameStatus':'private' if private else 'confirmed'}]}
        rows=records([g('a','A','박가을','1991-01-01'),g('b','B','박가을','1992-01-01'),g('c','C','비밀','1991-01-01',True)])
        self.assertIsNone(rows[-1]['legalNames'])
        self.assertEqual(candidates(rows,set())[0]['category'],'same_name_date_conflict')
    def test_native_script(self):
        self.assertTrue(missing_native({'nationalities':['CN'],'legalVariants':['Yáng Wǎnlín']}))
        self.assertFalse(missing_native({'nationalities':['CN'],'legalVariants':['杨宛霖']}))
