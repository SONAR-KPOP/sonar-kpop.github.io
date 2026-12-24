import json
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from collectors import websub


CHANNEL = 'UC' + 'a' * 22
UNVERIFIED = 'UC' + 'b' * 22
VIDEO = 'v1234567890'
DATE = '2026-12-01T00:00:00Z'
SOURCE = {
    'id': 'official', 'groupIds': ['a'], 'platform': 'youtube',
    'official': True, 'platformId': CHANNEL, 'collectionEnabled': True,
    'verificationStatus': 'VERIFIED',
    'verification': {'evidenceUrl': 'https://example.com/profile', 'checkedAt': DATE},
}
CONFIG = {
    'groups': [{'id': 'a', 'gender': 'girl'}],
    'members': [],
    'channels': [SOURCE, {**SOURCE, 'id': 'unverified', 'platformId': UNVERIFIED, 'verificationStatus': 'PENDING'}],
}


def event(seq=1, channel=CHANNEL):
    return {'seq': seq, 'videoId': VIDEO, 'channelId': channel, 'publishedAt': DATE, 'updatedAt': DATE}


class WebSubTests(unittest.TestCase):
    def test_receiver_request_identifies_sonar_without_following_redirects(self):
        opener = Mock()
        opener.open.return_value = BytesIO(b'{"events":[],"nextCursor":0}')
        with patch.object(websub, 'build_opener', return_value=opener) as build:
            self.assertEqual(websub.fetch_events('https://receiver.example', 'token', 0), ([], 0))
        request = opener.open.call_args.args[0]
        self.assertTrue(request.get_header('User-agent', '').startswith('SONAR-WebSub/'))
        self.assertIsInstance(build.call_args.args[0], websub.NoRedirect)

    def test_batch_rejects_invalid_sequence_or_cursor(self):
        with self.assertRaises(ValueError):
            websub.validate_batch({'events': [event(2), event(1)], 'nextCursor': 2}, 0)
        with self.assertRaises(ValueError):
            websub.validate_batch({'events': [event(1)], 'nextCursor': 999}, 0)
        self.assertEqual(websub.validate_batch({'events': [event(1)], 'nextCursor': 1}, 0), ([event(1)], 1))

    def test_inactive_or_changed_official_sources_are_excluded(self):
        self.assertEqual(list(websub.subscription_sources(CONFIG, CONFIG)), [CHANNEL])
        changed = {**CONFIG, 'channels': [{**SOURCE, 'platformId': UNVERIFIED}]}
        self.assertEqual(list(websub.subscription_sources(changed, CONFIG)), [])
        disabled = {**CONFIG, 'channels': [{**SOURCE, 'collectionEnabled': False}]}
        self.assertEqual(list(websub.subscription_sources(disabled, CONFIG)), [])

    def test_targeted_ingest_preserves_archive_and_acknowledges_after_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            prior = {'id': 'youtube__existing001', 'platformId': 'existing001'}
            websub.write(output / 'catalog.json', CONFIG)
            websub.write(output / 'content' / f"{prior['id']}.json", prior)
            api = Mock()
            api.videos.return_value = [
                {'id': VIDEO, 'snippet': {'channelId': CHANNEL}, 'status': {'privacyStatus': 'public'}},
            ]
            updated = {'id': 'youtube__' + VIDEO, 'platformId': VIDEO, 'groupIds': ['a'], 'memberIds': []}
            parent = output / 'websub-state.json'
            with patch.object(websub, 'read_config', return_value=CONFIG), \
                 patch.object(websub, 'read_overrides', return_value={'videos': {}}), \
                 patch.object(websub, 'normalize', return_value=updated), \
                 patch.object(websub, 'publish') as publish:
                publish.side_effect = OSError('interrupted')
                with self.assertRaises(OSError):
                    websub.apply_events(api, [event(1), event(2, UNVERIFIED)], 2, output)
                self.assertFalse(parent.exists())
                publish.side_effect = None
                websub.apply_events(api, [event(1), event(2, UNVERIFIED)], 2, output)
                self.assertEqual(publish.call_args.args[0], [prior, updated])
            self.assertEqual(api.videos.call_args.args[0], {VIDEO})
            self.assertEqual(json.loads(parent.read_text(encoding='utf-8')), {'cursor': 2})

    def test_live_projection_only_replaces_ids_in_the_notification(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            live = {'platformId': 'live1234567'}
            new_live = {'platformId': VIDEO}
            prior_feed = {'updatedAt': DATE, 'items': [live], 'stations': []}
            prior_candidates = {'ids': [live['platformId']], 'scheduledStarts': {live['platformId']: DATE}}
            websub.write(output / 'live.json', {'items': [new_live], 'stations': []})
            websub.write(output / 'live-candidates.json', {'ids': [VIDEO]})
            websub.preserve_live_projection(output, {VIDEO}, prior_feed, prior_candidates)
            self.assertEqual(websub.read_json(output / 'live.json', {})['items'], [live, new_live])
            index = websub.read_json(output / 'live-candidates.json', {})
            self.assertEqual(index['ids'], [live['platformId'], VIDEO])
            self.assertEqual(index['scheduledStarts'], prior_candidates['scheduledStarts'])

    def test_confirmed_upload_updates_only_matching_complete_activity_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            path = output / 'channel-activity.json'
            entry = {'channelId': CHANNEL, 'configuredIdentity': CHANNEL, 'complete': True,
                     'checkedAt': DATE, 'uploads': []}
            websub.write(path, {'channels': {'official': entry, 'unverified': {**entry, 'complete': False}}})
            websub.merge_activity_uploads(
                output, CONFIG,
                [(SOURCE, {'id': VIDEO, 'at': DATE}),
                 ({**SOURCE, 'id': 'unverified'}, {'id': VIDEO, 'at': DATE})],
                websub.stamp(DATE),
            )
            cache = websub.read_json(path, {})
            self.assertEqual(cache['channels']['official']['checkedAt'], DATE)
            self.assertEqual(cache['channels']['official']['uploads'], [{'id': VIDEO, 'at': DATE}])
            self.assertEqual(cache['channels']['unverified']['uploads'], [])
            self.assertEqual(cache['groups']['a']['uploads_7d'], 1)

    def test_metadata_must_match_notification_channel(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            websub.write(output / 'catalog.json', CONFIG)
            api = Mock()
            api.videos.return_value = [
                {'id': VIDEO, 'snippet': {'channelId': UNVERIFIED}, 'status': {'privacyStatus': 'public'}},
            ]
            with patch.object(websub, 'read_config', return_value=CONFIG), \
                 patch.object(websub, 'read_overrides', return_value={'videos': {}}), \
                 patch.object(websub, 'publish') as publish:
                websub.apply_events(api, [event()], 1, output)
                publish.assert_not_called()

    def test_missing_video_retries_before_advancing_cursor(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            websub.write(output / 'catalog.json', CONFIG)
            api = Mock()
            api.videos.return_value = []
            path = output / 'websub-state.json'
            with patch.object(websub, 'read_config', return_value=CONFIG), \
                 patch.object(websub, 'read_overrides', return_value={'videos': {}}):
                websub.apply_events(api, [event()], 1, output)
                self.assertEqual(websub.read_json(path, {}), {'cursor': 0, 'missingAttempts': 1})
                websub.apply_events(api, [event()], 1, output)
                self.assertEqual(websub.read_json(path, {}), {'cursor': 0, 'missingAttempts': 2})
                websub.apply_events(api, [event()], 1, output)
                self.assertEqual(websub.read_json(path, {}), {'cursor': 1})

    def test_metadata_transport_failure_preserves_cursor(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            websub.write(output / 'catalog.json', CONFIG)
            api = Mock()
            api.videos.side_effect = RuntimeError('YouTube connection failed after retries.')
            with patch.object(websub, 'read_config', return_value=CONFIG), \
                 patch.object(websub, 'read_overrides', return_value={'videos': {}}):
                websub.apply_events(api, [event()], 1, output)
            self.assertFalse((output / 'websub-state.json').exists())
