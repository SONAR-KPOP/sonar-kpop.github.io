import unittest
from collectors.member_metadata import validate_member_metadata

class OwnerDateTest(unittest.TestCase):
    def test_locked_durable_owner_date(self):
        m={'birthDate':'1994','birthDatePrecision':'year','profileSources':{'birthDate':{'sourceType':'manual-admin','verificationStatus':'manual_reviewed','locked':True,'ownerDecisionRef':'reports/legal-name-owner-feedback-20261220-round2.json','checkedAt':'2026-12-20'}}}
        validate_member_metadata(m)
        m['profileSources']['birthDate']['locked']=False
        with self.assertRaises(ValueError):validate_member_metadata(m)
