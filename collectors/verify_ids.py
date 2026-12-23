"""Read-only audit of the initial SONAR migration, before any later allocations."""
import argparse
import csv
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from uuid import UUID

from .migrate_ids import SEED, bootstrap_plan
from .registry import load_bundles
from .sonar_ids import parse_id


def audit(path, seed=SEED):
    identities, legacy, counters = {}, {}, Counter()
    with seed.open(encoding='utf8') as stream:
        for ns, key, uid, sid, alias in csv.reader(stream, delimiter='\t'):
            code, number = parse_id(sid)
            if ns not in ('artist','member') or not key or str(UUID(uid)) != uid or uid in identities:
                raise ValueError(f'Invalid seed identity: {key}')
            identities[uid] = sid
            counters[code] += 1
            keys = [(ns, key)]
            if alias != '-':
                if ns != 'member' or not alias:
                    raise ValueError('Invalid solo link')
                keys.append(('artist', alias))
            for item in keys:
                if item in legacy:
                    raise ValueError(f'Duplicate legacy key: {item}')
                legacy[item] = uid
    if len(set(identities.values())) != len(identities):
        raise ValueError('Repeated SONAR ID')
    for sid in identities.values():
        code, number = parse_id(sid)
        if number > counters[code]:
            raise ValueError(f'Unexpected gap: {sid}')
    expected = {
        'sonar_entities': set(identities.items()),
        'sonar_history': {(sid, uid) for uid, sid in identities.items()},
        'sonar_numbers': set(counters.items()),
        'sonar_legacy': {(*key, uid) for key, uid in legacy.items()},
    }
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('SQLite integrity failure')
        for table, rows in expected.items():
            actual = db.execute(f'SELECT * FROM {table}').fetchall()
            if len(actual) != len(rows) or set(actual) != rows:
                raise ValueError(f'Bootstrap mismatch in {table}')
    return dict(identities=len(identities), mapped=len(legacy), prefixes=dict(counters),
                seedSha256=hashlib.sha256(seed.read_bytes()).hexdigest())


def verify(path):
    result = audit(path)
    bundles = load_bundles()[0]
    rows, review = bootstrap_plan(bundles)
    groups = {}
    for key, (owner, _) in rows.items():
        groups.setdefault(':'.join(owner), []).append(':'.join(key))
    with SEED.open(encoding='utf8') as stream:
        for ns, key, uid, sid, alias in csv.reader(stream, delimiter='\t'):
            owner = (ns, key)
            expected = (owner, parse_id(sid)[0])
            if rows.pop(owner, None) != expected:
                raise ValueError(f'Registry mismatch: {owner}')
            if alias != '-' and rows.pop(('artist', alias), None) != expected:
                raise ValueError(f'Solo mismatch: {alias}')
    if rows:
        raise ValueError('Registry contains unaccounted keys')
    records = {'artist:'+g['id']: g.get('personProfile', {}) for g in bundles}
    records.update({'member:'+m['id']: m for g in bundles for m in g['members']})
    result['held'] = review['held']
    result['candidates'] = []
    for case in review['possibleDuplicates']:
        owners = set(case['candidates'])
        # A member can carry the alias and birth date of a linked solo profile.
        sources = {}
        urls = []
        for owner in owners:
            owner_urls = set()
            for key in groups[owner]:
                profile = records[key]
                url = profile.get('profileSources', {}).get('birthDate', {}).get('sourceUrl')
                sources[key] = url
                if url:
                    owner_urls.add(url)
            urls.extend(owner_urls)
        result['candidates'].append(dict(case, dateSources=sources,
            sharedDateSource=len(urls)!=len(set(urls))))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger', type=Path)
    print(json.dumps(verify(parser.parse_args().ledger), ensure_ascii=False, indent=2, sort_keys=True))
