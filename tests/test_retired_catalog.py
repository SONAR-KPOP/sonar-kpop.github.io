import json
import unittest
from collectors.registry import CONFIG, load_bundles, load_config

class RetiredCatalogTests(unittest.TestCase):
    def test_retired_boy_groups_excluded_but_preserved(self):
        report=json.loads((CONFIG.parent/'reports/retired-empty-boy-groups-20261221.json').read_text(encoding='utf8'))
        ids={g['id'] for g in report['groups']}
        self.assertEqual(len(ids),84)
        active=load_bundles()[0]
        historic=load_bundles(include_retired=True)[0]
        self.assertFalse(ids & {g['id'] for g in active})
        self.assertEqual({g['id'] for g in historic if g['id'] in ids and g['gender']=='boy' and not g['members']},ids)
        catalog=load_config()
        self.assertFalse(ids & {g['id'] for g in catalog['groups']})
        self.assertFalse(ids & set(catalog['collectionGroupIds']))
        self.assertFalse(ids & {gid for c in catalog['channels'] for gid in c['groupIds']})
