"""Consume signed, queued YouTube notifications using SONAR's existing video adapter."""
import argparse
import json
import os
import re
import time
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .activity import effective_upload, group_snapshot
from .publish import DATA, now, publish, write
from .quota import BudgetExceeded, QuotaGuard
from .source_policy import reviewed_dedicated_channel, scope_video
from .upload_cadence import stamp
from .youtube import YouTube, normalize, read_config, read_overrides


CHANNEL_ID = re.compile(r'UC[A-Za-z0-9_-]{22}')
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
BATCH_SIZE = 50
MAX_RESPONSE = 128 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def subscription_sources(config, catalog):
    owners = {g['id'] for g in config['groups']
              if g.get('gender') == 'girl' and g.get('directoryVisibility') != 'agency-only'}
    catalog_sources = {c['id']: c for c in catalog['channels']}
    result = {}
    for source in config['channels']:
        group_ids = source.get('groupIds', [])
        if len(group_ids) != 1 or group_ids[0] not in owners:
            continue
        if not source.get('collectionEnabled', True) or not reviewed_dedicated_channel(source, group_ids[0]):
            continue
        resolved = catalog_sources.get(source['id'], {})
        channel_id = resolved.get('platformId') or ''
        same_identity = (source.get('platformId') == channel_id if source.get('platformId')
                         else source.get('handle') and source['handle'] == resolved.get('handle'))
        if (same_identity and CHANNEL_ID.fullmatch(channel_id)
                and resolved.get('collectionEnabled', True) and not resolved.get('unavailableReason')
                and resolved.get('groupIds') == group_ids):
            result[channel_id] = resolved
    return result


def validate_batch(payload, cursor):
    events = payload.get('events') if isinstance(payload, dict) else None
    if not isinstance(events, list) or len(events) > BATCH_SIZE:
        raise ValueError('Invalid WebSub event batch.')
    for row in events:
        if (not isinstance(row, dict)
                or type(row.get('seq')) is not int or row['seq'] <= cursor
                or not isinstance(row.get('videoId'), str) or not VIDEO_ID.fullmatch(row['videoId'])
                or not isinstance(row.get('channelId'), str) or not CHANNEL_ID.fullmatch(row['channelId'])
                or stamp(row.get('publishedAt')) is None or stamp(row.get('updatedAt')) is None):
            raise ValueError('Invalid WebSub event.')
        cursor = row['seq']
    if type(payload.get('nextCursor')) is not int or payload['nextCursor'] != cursor:
        raise ValueError('Invalid WebSub event cursor.')
    return events, cursor


EVENT_USER_AGENT = 'SONAR-WebSub/1.0 (+https://github.com/SONARKPOP/SONAR)'


def event_request_headers(token, extra_headers=None):
    return {**(extra_headers or {}), 'Authorization': 'Bearer ' + token,
            'Accept': 'application/json', 'User-Agent': EVENT_USER_AGENT}


def fetch_events(receiver_url, token, cursor, extra_headers=None):
    url = urlsplit(receiver_url)
    if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError('WebSub receiver must be an HTTPS base URL.')
    query = urlencode({'after': cursor, 'limit': BATCH_SIZE})
    request = Request(receiver_url.rstrip('/') + '/events?' + query,
                      headers=event_request_headers(token, extra_headers))
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        content = response.read(MAX_RESPONSE + 1)
    if len(content) > MAX_RESPONSE:
        raise ValueError('WebSub event batch is too large.')
    return validate_batch(json.loads(content), cursor)


def preserve_live_projection(output, updated_ids, prior_feed, prior_candidates):
    # Archive records can lag the independent live refresher. Of the newly
    # generated feed and candidates, keep only entries this batch checked.
    feed_path = output / 'live.json'
    if prior_feed and feed_path.exists():
        updated = read_json(feed_path, {})
        merged = {'updatedAt': prior_feed.get('updatedAt')}
        for key in ('items', 'stations'):
            merged[key] = sorted(
                [v for v in prior_feed.get(key, []) if v['platformId'] not in updated_ids] +
                [v for v in updated.get(key, []) if v['platformId'] in updated_ids],
                key=lambda video: video['platformId'],
            )
        if any(merged[key] != prior_feed.get(key, []) for key in ('items', 'stations')):
            merged['updatedAt'] = now()
        write(feed_path, merged)
    index_path = output / 'live-candidates.json'
    if prior_candidates and index_path.exists():
        updated = read_json(index_path, {})
        ids = (set(prior_candidates['ids']) - updated_ids) | (set(updated['ids']) & updated_ids)
        starts = {v: value for v, value in prior_candidates.get('scheduledStarts', {}).items()
                  if v not in updated_ids}
        starts.update({v: value for v, value in updated.get('scheduledStarts', {}).items() if v in updated_ids})
        write(index_path, {'ids': sorted(ids), **({'scheduledStarts': starts} if starts else {})})


def merge_activity_uploads(output, catalog, uploads, current):
    path = output / 'channel-activity.json'
    state = read_json(path, {})
    channels = state.get('channels', {})
    affected_groups = set()
    for source, upload in uploads:
        entry = channels.get(source['id'], {})
        identities = {source.get('platformId'), source.get('handle')} - {None, ''}
        if (not entry.get('complete') or entry.get('error') or entry.get('channelId') != source['platformId']
                or entry.get('configuredIdentity') not in identities):
            continue
        by_id = {item['id']: item for item in entry.get('uploads', [])}
        if by_id.get(upload['id']) == upload:
            continue
        by_id[upload['id']] = upload
        entry['uploads'] = list(by_id.values())
        affected_groups.update(source['groupIds'])
    if affected_groups:
        snapshots = state.setdefault('groups', {})
        for group in catalog['groups']:
            if group['id'] in affected_groups:
                snapshots[group['id']] = group_snapshot(group, catalog['channels'], channels, current)
        write(path, state)


def apply_events(api, events, next_cursor, output=DATA, fast_feed=None):
    catalog = read_json(output / 'catalog.json', None)
    if catalog is None:
        return
    config = read_config()
    sources = subscription_sources(config, catalog)
    expected = {row['videoId']: row['channelId'] for row in events if row['channelId'] in sources}
    replacements = {}
    activity_uploads = []
    current = time.time()
    state_path = output / 'websub-state.json'
    if expected:
        groups = {g['id'] for g in catalog['groups']}
        members = {m['id'] for m in catalog['members']}
        overrides = read_overrides()['videos']
        try:
            metadata = api.videos(set(expected))
        except BudgetExceeded:
            raise
        except RuntimeError:
            print('::warning::WebSub video metadata unavailable; cursor retained.')
            return
        if fast_feed:
            try:
                fast_feed(metadata, events, config, catalog)
            except Exception:
                print('::warning::Cloudflare feed unavailable; normal archive processing continues.')
        if expected.keys() - {v['id'] for v in metadata}:
            state = read_json(state_path, {'cursor': 0})
            attempts = state.get('missingAttempts', 0) + 1
            if attempts < 3:
                write(state_path, {**state, 'missingAttempts': attempts})
                print('::warning::Some WebSub videos are not available yet; the batch will retry.')
                return
            print('::warning::Some WebSub videos are still unavailable after three checks; scheduled reconciliation continues.')
        for raw in metadata:
            video_id = raw['id']
            channel_id = raw['snippet']['channelId']
            if expected.get(video_id) != channel_id or raw.get('status', {}).get('privacyStatus') != 'public':
                continue
            record = scope_video(normalize(raw, sources[channel_id], config, overrides.get(video_id)), groups, members)
            if record['groupIds'] or record.get('appearanceLinks'):
                replacements[record['id']] = record
            upload = effective_upload(raw, current)
            if upload:
                activity_uploads.append((sources[channel_id], upload))
    # Keep the previous scan timestamp and completeness. A push only proves
    # the specific upload and cannot attest to all intervening uploads.
    merge_activity_uploads(output, catalog, activity_uploads, current)
    if replacements:
        records = {}
        for directory in ('content', 'review-content'):
            for path in (output / directory).glob('*.json'):
                record = read_json(path, None)
                if record and not record.get('demo'):
                    records.setdefault(record['id'], record)
        records.update(replacements)
        prior_feed = read_json(output / 'live.json', {})
        prior_candidates = read_json(output / 'live-candidates.json', {})
        publish(list(records.values()), catalog, output=output)
        preserve_live_projection(output, {r['platformId'] for r in replacements.values()}, prior_feed, prior_candidates)
    write(state_path, {'cursor': next_cursor})
    print(f'WebSub: {len(events)} notifications, {len(replacements)} videos processed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channels', action='store_true', help='Print the reviewed subscription channel IDs.')
    args = parser.parse_args()
    if args.channels:
        catalog = read_json(DATA / 'catalog.json', None)
        if catalog is None:
            parser.error('Published catalog is needed to verify resolved channel IDs.')
        print(json.dumps(sorted(subscription_sources(read_config(), catalog))))
        return
    url, token = os.environ.get('WEBSUB_RECEIVER_URL'), os.environ.get('WEBSUB_EVENTS_TOKEN')
    if not url or not token:
        return
    cursor = read_json(DATA / 'websub-state.json', {}).get('cursor', 0)
    try:
        events, next_cursor = fetch_events(url, token, cursor)
    except (URLError, OSError, ValueError):
        print('::warning::WebSub events unavailable; cursor retained.')
        return
    if events:
        from .websub_remote_feed import push_classified_metadata
        def fast_feed(metadata, rows, config, catalog):
            push_classified_metadata(url, token, metadata, rows, config, catalog)
        try:
            apply_events(YouTube(os.environ.get('YOUTUBE_API_KEY'), budget=QuotaGuard(DATA / 'collection-state.json')),
                         events, next_cursor, fast_feed=fast_feed)
        except BudgetExceeded:
            print('::warning::WebSub import deferred by YouTube API quota; cursor retained.')
    else:
        print('WebSub queue checked: no new notifications.')


if __name__ == '__main__':
    main()
