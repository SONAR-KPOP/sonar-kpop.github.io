import tempfile
import unittest
from pathlib import Path
from collectors.registry import load_bundles, load_config
from collectors.migrate_ids import migrate
from collectors.reviewed_people import apply_review, policy
from collectors.sonar_ids import RegistryIds


class ReviewedPeople(unittest.TestCase):
    def test_person_rules_and_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp)/'ids.sqlite'
            migrate(load_bundles()[0], ledger)
            ids = RegistryIds(ledger)
            before = ids.lookup('member','artms-heejin')
            apply_review(ledger)
            apply_review(ledger)
            self.assertEqual(before, ids.lookup('member','artms-heejin'))
            for case in policy()['links']:
                self.assertEqual(len({ids.person(*key.split(':')) for key in case['ids']}),1)
                self.assertTrue(ids.person(*case['ids'][0].split(':')))
            for a,b in policy()['separate']:
                left,right = [ids.person(*key.split(':')) for key in (a,b)]
                self.assertTrue(left and right and left != right)
            self.assertIsNone(ids.person('artist','kim-nam-joo-actor'))

    def test_current_profiles(self):
        groups={g['id']:g for g in load_config()['groups']}
        for key,dob in [('kim-nam-joo','1995-04-15'),('nicole','1991-10-07'),('jia','1989-02-03'),('youra','1993-02-17')]:
            self.assertEqual(groups[key]['personProfile']['birthDate'],dob)
            self.assertFalse(groups[key].get('agencyHistory'))
        self.assertFalse(groups['youra']['personProfile'].get('educationHistory'))
        self.assertTrue(groups['kim-nam-joo']['personProfile']['educationHistory'])
        self.assertEqual(groups['youra']['soloDebutDate'],'2018-10-01')

    def test_owner_confirmed_gender_and_solo_links(self):
        config = load_config()
        groups = {g['id']:g for g in config['groups']}
        members = {m['id']:m for m in config['members']}
        self.assertEqual(groups['rose']['reviewedMemberId'], 'bp-rose')
        self.assertEqual(groups['sole']['reviewedMemberId'], 'person-0efa1e0d9b033b21')
        self.assertEqual(members['person-e0bb5bd93269e594']['gender'], 'f')
        self.assertEqual(members['allday-project-member-6f3f00eb9f41']['gender'], 'm')
