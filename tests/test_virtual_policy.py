import unittest
from collectors.virtual_policy import is_virtual,fictional_profile
from collectors.catalog_identity_audit import records

class VirtualPolicyTest(unittest.TestCase):
    def test_fictional_data_excluded_from_real_audit(self):
        person={'id':'v1','name':'A','birthDate':'2626-08-19','legalNames':{'und':'B'}}
        group={'id':'owis','name':'OWIS','members':[person]}
        self.assertTrue(is_virtual(group,person))
        self.assertEqual(records([group]),[])
        self.assertEqual(fictional_profile(person)['birthDate'],'2626-08-19')
        self.assertEqual(person['birthDate'],'2626-08-19')
