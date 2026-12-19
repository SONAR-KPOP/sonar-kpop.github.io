"""Validate and apply owner-reviewed profile fields over the source registry."""
import copy
import json
import os
import re
from datetime import date, datetime
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ID = re.compile(r'[a-z0-9][a-z0-9-]{0,89}')
PERSON_FIELDS = {'birthDate', 'birthPlace', 'nationalities', 'schools', 'survivalShows'}
LIST_FIELDS = {'nationalities', 'schools', 'survivalShows', 'aliases'}
STRUCTURED_FIELDS = {'agencyHistory', 'officialLinks'}
ARTIST_FIELDS = PERSON_FIELDS | STRUCTURED_FIELDS | {'nameKo', 'nameEn', 'debutDate', 'aliases', 'directoryVisibility'}
MEMBER_FIELDS = PERSON_FIELDS | {'name', 'nameEn', 'aliases', 'joinDate', 'leaveDate', 'memberStatus'}
SNAPSHOT = 'admin-profile-overrides.json'
MAX_BYTES = 1024 * 1024


def date_value(value, allow_yearless):
    if allow_yearless and re.fullmatch(r'--[0-9]{2}-[0-9]{2}', value):
        date.fromisoformat('2000' + value[1:])
        return 'month-day'
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        raise ValueError('Invalid date format.')
    date.fromisoformat(value)
    return 'day'


def validate_snapshot(snapshot):
    if (not isinstance(snapshot, dict) or snapshot.get('schemaVersion') != 1 or
            not isinstance(snapshot.get('edits'), list) or len(snapshot['edits']) > 3500):
        raise ValueError('Invalid administrator snapshot.')
    normalized = []
    seen = set()
    for edit in snapshot['edits']:
        if not isinstance(edit, dict):
            raise ValueError('Invalid administrator edit.')
        artist, target, field, value, source, saved_at = (
            edit.get(key) for key in ('artist', 'target', 'field', 'value', 'source', 'savedAt'))
        if not all(isinstance(x, str) for x in (artist, target, field, value, source, saved_at)):
            raise ValueError('Administrator edit fields must be strings.')
        if not ID.fullmatch(artist) or not ID.fullmatch(target):
            raise ValueError('Invalid artist or member ID.')
        if field not in (ARTIST_FIELDS if target == artist else MEMBER_FIELDS):
            raise ValueError('Unsupported administrator field.')
        if not value or not value.strip() or len(value) > (12000 if field in STRUCTURED_FIELDS else 600) or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('Invalid administrator field value.')
        if field in STRUCTURED_FIELDS:
            rows = json.loads(value)
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError('Expected a list of records.')
            if field == 'agencyHistory' and any(not isinstance(r.get('name'), str) or not r['name'].strip()
                                               or r.get('status') not in ('current', 'former') for r in rows):
                raise ValueError('Invalid agency history.')
        if field == 'memberStatus' and value not in ('current', 'former'):
            raise ValueError('Invalid membership status.')
        if field == 'directoryVisibility' and value not in ('visible', 'agency-only'):
            raise ValueError('Invalid directory visibility.')
        if field.endswith('Date'):
            date_value(value, field == 'birthDate')
        url = urlsplit(source)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or len(source) > 600:
            raise ValueError('Invalid public source URL.')
        if datetime.fromisoformat(saved_at.replace('Z', '+00:00')).tzinfo is None:
            raise ValueError('Invalid administrator timestamp.')
        key = artist, target, field
        if key in seen:
            raise ValueError('Duplicate administrator field.')
        seen.add(key)
        normalized.append(dict(artist=artist, target=target, field=field, value=value, source=source, savedAt=saved_at))
    return {'schemaVersion': 1, 'edits': sorted(normalized, key=lambda row: (row['artist'], row['target'], row['field']))}


def apply_edits(bundles, edits):
    if not edits:
        return bundles
    edits = validate_snapshot({'schemaVersion': 1, 'edits': edits})['edits']
    updated = list(bundles)
    indices = {group['id']: index for index, group in enumerate(updated)}
    edited_groups = {}
    for row in edits:
        artist, target, field, value = (row[key] for key in ('artist', 'target', 'field', 'value'))
        if artist not in indices:
            raise ValueError(f'Unknown administrator artist ID: {artist}')
        if artist not in edited_groups:
            index = indices[artist]
            updated[index] = edited_groups[artist] = copy.deepcopy(updated[index])
        group = edited_groups[artist]
        if target != artist:
            record = next((m for m in group['members'] if m['id'] == target and m['groupId'] == artist), None)
            if record is None:
                raise ValueError(f'Member {target} is not registered under {artist}.')
        elif field in PERSON_FIELDS:
            if group.get('artistType') != 'solo':
                raise ValueError(f'Only solo artists have person profiles: {artist}')
            record = group.setdefault('personProfile', {})
        else:
            record = group
        if field in ('memberStatus', 'joinDate', 'leaveDate'):
            histories = record.setdefault('membershipHistory', [])
            membership = next((r for r in histories if r.get('groupId') == artist), None)
            if membership is None:
                membership = {'groupId': artist}
                histories.append(membership)
            membership[{'memberStatus': 'status', 'joinDate': 'startDate', 'leaveDate': 'endDate'}[field]] = value
            membership.update(sourceUrl=row['source'], sourceCheckedAt=row['savedAt'][:10])
            roster = group.get('memberRoster')
            if field == 'memberStatus' and roster:
                for key in ('current', 'former'):
                    roster[key] = [name for name in roster[key] if name != record['name']]
                roster[value].append(record['name'])
                roster['formerEvidenceUrl' if value == 'former' else 'evidenceUrl'] = row['source']
        elif field in STRUCTURED_FIELDS:
            record[field] = json.loads(value)
            if field == 'officialLinks':
                for link in record[field]:
                    link.update(evidenceUrl=row['source'], checkedAt=row['savedAt'][:10])
        elif field in LIST_FIELDS:
            record[field] = list(dict.fromkeys(v.strip() for v in value.split(',') if v.strip()))
        else:
            if field == 'name' and target != artist and group.get('memberRoster'):
                for key in ('current', 'former'):
                    roster = group['memberRoster'][key]
                    group['memberRoster'][key] = [value if n == record['name'] else n for n in roster]
            record[field] = value
        if field == 'birthDate':
            record['birthDatePrecision'] = date_value(value, allow_yearless=True)
        elif field == 'debutDate':
            record['debutYear'] = date.fromisoformat(value).year
        evidence = {'sourceUrl': row['source'], 'checkedAt': row['savedAt'][:10], 'savedAt': row['savedAt'],
                    'sourceType': 'manual-admin', 'verificationStatus': 'manual_reviewed'}
        record.setdefault('profileSources', {})[field] = evidence
    return updated


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def pull(admin_origin, service_token, export_token, config_dir):
    from .publish import write
    from .registry import load_bundles, validate

    origin = urlsplit(admin_origin)
    if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password or
            origin.path not in ('', '/') or origin.query or origin.fragment):
        raise ValueError('Invalid administrator HTTPS origin.')
    request = Request(admin_origin.rstrip('/') + '/api/export', headers={
        'Accept': 'application/json', 'User-Agent': 'SONAR-Admin-Sync/1.0',
        'Authorization': f'Bearer {export_token}', 'OAI-Sites-Authorization': f'Bearer {service_token}',
    })
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Administrator snapshot exceeded limit.')
    snapshot = validate_snapshot(json.loads(raw))
    bundles, shared, taxonomy, _ = load_bundles(config_dir)
    validate(apply_edits(bundles, snapshot['edits']), shared, taxonomy)
    path = config_dir / SNAPSHOT
    if snapshot['edits'] or path.exists():
        write(path, snapshot)
    return len(snapshot['edits'])


def main():
    from .registry import CONFIG
    url, service, export = (os.environ.get(key) for key in
                            ('SONAR_ADMIN_URL', 'SONAR_ADMIN_SITES_TOKEN', 'SONAR_ADMIN_EXPORT_TOKEN'))
    if not all((url, service, export)):
        return
    try:
        count = pull(url, service, export, CONFIG)
    except (URLError, ValueError, OSError):
        print('::warning::Administrator profile snapshot unavailable or invalid; last approved registry remains in use.')
        return
    print(f'Administrator profile snapshot checked: {count} approved fields.')


if __name__ == '__main__':
    main()
