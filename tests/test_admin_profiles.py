import copy
import unittest

from collectors.admin_profiles import apply_edits, validate_snapshot
from collectors.registry import load_bundles, validate


def edit(artist, target, field, value):
    return {'id': 1, 'artist': artist, 'target': target, 'field': field, 'value': value,
            'source': 'https://example.com/artist', 'savedAt': '2026-12-05T01:20:00Z'}


class AdminProfilesTest(unittest.TestCase):
    def setUp(self):
        self.base = [{'id': 'snsd', 'nameKo': '기본', 'debutYear': 2007, 'artistType': 'group',
                      'members': [{'id': 'snsd-yuri', 'name': '유리', 'groupId': 'snsd'}]},
                     {'id': 'jo-yuri', 'artistType': 'solo', 'members': []}]

    def test_field_wins_over_imported_base_and_reset_reveals_base(self):
        base = copy.deepcopy(self.base)
        rows = [edit('snsd', 'snsd', 'debutDate', '2007-08-05'),
                edit('snsd', 'snsd-yuri', 'birthDate', '--12-05'),
                edit('jo-yuri', 'jo-yuri', 'birthDate', '2001-10-22')]
        merged = apply_edits(self.base, rows)
        self.assertEqual(merged[0]['debutYear'], 2007)
        self.assertEqual(merged[0]['members'][0]['birthDate'], '--12-05')
        self.assertEqual(merged[1]['personProfile']['birthDatePrecision'], 'day')
        self.assertEqual(merged[0]['members'][0]['profileSources']['birthDate']['verificationStatus'], 'manual_reviewed')
        self.assertEqual(self.base, base)
        self.assertEqual(apply_edits(self.base, []), base)

    def test_name_collision_does_not_allow_foreign_member(self):
        with self.assertRaises(ValueError):
            apply_edits(self.base, [edit('jo-yuri', 'snsd-yuri', 'name', '조유리')])
        with self.assertRaises(ValueError):
            apply_edits(self.base, [edit('snsd', 'snsd', 'birthDate', '--12-05')])

    def test_snapshot_rejects_duplicate_fields_and_unpublished_field(self):
        row = edit('snsd', 'snsd', 'debutDate', '2007-08-05')
        with self.assertRaises(ValueError):
            validate_snapshot({'schemaVersion': 1, 'edits': [row, row]})
        with self.assertRaises(ValueError):
            validate_snapshot({'schemaVersion': 1, 'edits': [{**row, 'field': 'relatedMemberIds'}]})

    def test_yearless_manual_date_passes_the_registry_validation_entry_point(self):
        bundles, shared, taxonomy, _ = load_bundles()
        updated = apply_edits(bundles, [edit('girls-generation', 'girls-generation-yuri', 'birthDate', '--12-05')])
        validate(updated, shared, taxonomy)
