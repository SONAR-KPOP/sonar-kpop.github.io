from datetime import date
import unittest

from collectors.workbook_registry import merge


class WorkbookRegistryTests(unittest.TestCase):
    def test_matches_ids_without_overwriting_known_facts_or_copying_group_contracts(self):
        profile = {'id': 'person-1', 'birthDate': '2000-01-01', 'birthPlace': 'Mexico'}
        minor = {'id': 'person-2', 'birthDate': '2010-01-01'}
        group = {'id': 'registered', 'members': [profile, minor]}
        url = 'https://example.org/profile'
        tables = {
            'ID매핑': [('그룹', 'registered', 'g-1'), ('멤버', 'person-1', 'p-1'), ('멤버', 'person-2', 'p-2')],
            '인물': [('p-1', '아이사', None, None, '2000-01-01', '멕시코', 'MX', 'Other', None)],
            '근거': [
                ('p-1', None, '국적', '멕시코', url, 'public_source', None, None),
                ('p-1', None, '출신 지역', 'Other', url, 'public_source', None, None),
            ],
            '소속사이력': [('g-1', 'Agency', '현재', 'agency', 'agency-1', url, 'public_source')],
            '학력': [
                ('p-1', '아이사', '대학', 1, 'School', '졸업', None, url),
                ('p-2', '아이사', '고등학교', 1, 'School', '재학', None, url),
            ],
        }
        counts, review = merge([group], tables, date(2026, 12, 6))
        self.assertEqual(dict(counts), {'nationalities': 1, 'agencyHistory': 1, 'educationHistory': 1})
        self.assertEqual(profile['nationalities'], ['MX'])
        self.assertEqual(minor.get('nationalities'), None)
        self.assertNotIn('agencyHistory', profile)
        self.assertNotIn('educationHistory', minor)
        self.assertEqual(profile['birthPlace'], 'Mexico')
        self.assertEqual(review[0]['field'], 'birthPlace')
        self.assertFalse(merge([group], tables, date(2026, 12, 6))[0])
