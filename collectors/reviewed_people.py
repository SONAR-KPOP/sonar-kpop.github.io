"""Apply reviewed relationships on top of a restored bootstrap ledger."""
import argparse
import json
from pathlib import Path

from .registry import CONFIG, load_bundles
from .register_new_ids import register, replay_extension
from .sonar_ids import RegistryIds, _lookup, _next, parse_id


def policy(config=CONFIG):
    return json.loads((Path(config)/'reviewed-people.json').read_text(encoding='utf8'))


def annotate(bundles, rules):
    records = {'artist:'+g['id']: g for g in bundles}
    records.update({'member:'+m['id']:m for g in bundles for m in g['members']})
    seen = set()
    for row in rules['links']:
        primary = row['primary']
        if primary not in records:
            continue
        if primary not in row['ids'] or not primary.startswith('member:'):
            raise ValueError('Missing reviewed member')
        for key in row['ids']:
            if key not in records:
                continue
            if key in seen:
                raise ValueError('Overlapping identity groups')
            seen.add(key)
            record = records[key]
            record['reviewedMemberId'] = primary.split(':')[1]
            if key in row.get('history', {}):
                record['reviewedActivity'] = row['history'][key]


def apply_review(path):
    if not Path(path).is_file():
        raise FileNotFoundError('Restore the bootstrap ledger first')
    ids = RegistryIds(path)
    rules = policy()
    with ids._connection() as db:
        db.execute('BEGIN IMMEDIATE')
        for ref in rules['referenceOnly']:
            key = ref['key'].split(':')
            old = _lookup(db, key)
            if old:
                if old.uid != ref['uid']:
                    raise ValueError('Reference key already in use')
                continue
            sid = _next(db, 'f')
            db.execute('INSERT INTO sonar_entities VALUES (?,?)', (ref['uid'],sid))
            db.execute('INSERT INTO sonar_history VALUES (?,?)', (sid,ref['uid']))
            db.execute('INSERT INTO sonar_legacy VALUES (?,?,?)', (*key,ref['uid']))
    # Later roster discoveries are not in the immutable bootstrap seed. Replay
    # reserved extensions first, then allocate catalog-backed missing members.
    # Never create a ledger identity solely from a reviewed link typo.
    reviewed_keys = {k for link in rules['links'] for k in link['ids']}
    reviewed_keys.update(k for pair in rules['separate'] for k in pair)
    missing = {k.split(':', 1)[1] for k in reviewed_keys
               if k.startswith('member:') and not ids.lookup(*k.split(':', 1))}
    if missing:
        bundles = load_bundles()[0]
        known = {m['id'] for g in bundles for m in g['members']}
        if not missing <= known:
            raise ValueError('Unresolved member in reviewed link: ' + ', '.join(sorted(missing - known)))
        extension = CONFIG / 'sonar-ids-mixed.tsv'
        if extension.exists():
            replay_extension(path, extension)
        register(bundles, path)
    with ids._connection() as db:
        db.execute('BEGIN IMMEDIATE')
        targets = {}
        for link in rules['links']:
            members = {k:_lookup(db,k.split(':')) for k in link['ids']}
            main = members[link['primary']]
            if not main or any(not v for k,v in members.items() if k.startswith('member:')):
                raise ValueError('Unresolved member in reviewed link')
            if any(parse_id(v.sonar_id)[0] not in ('u','f') for v in members.values() if v):
                raise ValueError('Incompatible entity type')
            # Prefer an existing classified ID, then the reviewed member ID.
            uid = next((v.uid for v in members.values() if v and v.sonar_id.startswith('f')), main.uid)
            for key in members:
                if key in targets:
                    raise ValueError('Duplicate reviewed link')
                targets[key] = uid
        for pair in rules['separate']:
            values = [targets[k] if k in targets else _lookup(db,k.split(':')).uid for k in pair]
            if len(set(values)) != 2:
                raise ValueError('Cannot join excluded identities')
        db.execute('DELETE FROM sonar_person_links')
        db.executemany('INSERT INTO sonar_person_links VALUES (?,?,?)',
                       ((*key.split(':'),uid) for key,uid in targets.items()))
    return {'linkedSets':len(rules['links']), 'separatePairs':len(rules['separate']),
            'references':{r['key']:ids.person(*r['key'].split(':')).sonar_id for r in rules['referenceOnly']}}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger',type=Path)
    print(json.dumps(apply_review(parser.parse_args().ledger)))
