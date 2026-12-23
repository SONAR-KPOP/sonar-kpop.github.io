import unittest
from collectors.publish import content_refresh_time

class RefreshTimeTests(unittest.TestCase):
    def test_notification_newer_than_collection_report(self):
        report = {'updatedAt': '2026-12-06T03:00:00Z'}
        videos = [{'source': {'collectedAt': '2026-12-06T03:02:00.123456Z'}}]
        self.assertEqual(content_refresh_time(report, videos), '2026-12-06T03:02:00.123456Z')
    def test_report_newer_and_demo_ignored(self):
        report = {'updatedAt': '2026-12-06T03:00:00.100000Z'}
        videos = [{'source': {'collectedAt': '2026-12-06T03:00:00Z'}}, {'demo': True, 'source': {'collectedAt': '2027-01-01T00:00:00Z'}}]
        self.assertEqual(content_refresh_time(report, videos), report['updatedAt'])
