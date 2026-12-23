"""One-time registry import, with an immutable bootstrap snapshot for recovery."""
import argparse
import csv
from copy import deepcopy
import json
import os
import re
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from uuid import UUID, uuid4

from .registry import CONFIG, load_bundles
from .sonar_ids import RegistryIds, prefix, parse_id

SEED = CONFIG / 'sonar-ids.tsv'
# Reviewed legacy identities only. Never apply virtual status to future members by association.
VIRTUAL = set('irion feverse owis refund-sisters tea-party plave mave iiterniti fria stardays solaire-comet solaire-diamant'.split())
VIRTUAL_MEMBERS = set("""
person-ba26d51c4922de64 person-c2fde79154d6b217 person-97c743d9f1c18bfd
person-a689d70aa6652009 person-16ca70e517508814 person-92dcc08200b65842 person-a62ad8bf482db100 person-6f60b8dd1c3ef514 person-c3fac0c0cdc7aaed
person-0e8862dbabab1ef9 person-69ab7128797187a3
person-b1e8284a38650841 person-48c4cb964a0f4b98 person-ee02b66478511760 person-b77968475080819e
person-be0b374a80673a01 person-a380d0436e0914d6 person-183d3ee4bf8216be person-b43f48ab65b54787 person-d1c7084be036b96b
person-8d6e3ad51e31ff4b
person-6a124f3802a920ad
person-06740199b72a5c47 person-3bddc0dba9cb24f6 person-b39fd5e9ad4fc6ce person-41ff524c39c58aa8 person-30772faa511e362b person-7f4665e6b887b636
""".split())


def normalized(name):
    return ''.join(unicodedata.normalize('NFKC', name).casefold().split())


def plan(bundles):
    members = {m['id']: m for g in bundles for m in g['members']}
    rows, held, claims = {}, {}, Counter()
    for g in bundles:
        claims.update(g.get('relatedMemberIds', []))
    for mid, member in members.items():
        key = ('member', mid)
        gender = 'f' if mid == 'rescene-may' else member.get('gender', 'u')
        rows[key] = (key, prefix('person', gender, mid in VIRTUAL_MEMBERS))
    for g in bundles:
        gid = g['id']
        key = ('artist', gid)
        solo = g.get('artistType') == 'solo'
        gender = {'girl':'f', 'boy':'m', 'mixed':'c', 'unknown':'u'}[g.get('gender','unknown')]
        code = prefix('person' if solo else 'group', gender, gid in VIRTUAL)
        links = g.get('relatedMemberIds', [])
        if not links:
            rows[key] = (key, code)
            continue
        reason = None
        if not solo or len(links) != 1 or claims[links[0]] != 1:
            reason = 'multiple-links'
        else:
            mid = links[0]
            target = ('member', mid)
            old = rows[target][1]
            a = g.get('personProfile', {}).get('birthDate') or ''
            b = members[mid].get('birthDate') or ''
            if not (a.startswith(b) or b.startswith(a)):
                reason = 'birth-date-conflict'
            elif old[:-1] != code[:-1] or (old[-1] != 'u' and old != code):
                reason = 'classification-conflict'
        if reason:
            held[gid] = dict(reason=reason, memberIds=links,
                             artistDate=g.get('personProfile', {}).get('birthDate'),
                             memberDates=[members[k].get('birthDate') for k in links])
        else:
            rows[key] = rows[target] = (target, code)

    buckets = defaultdict(set)
    for g in bundles:
        for ns, record in [('artist', g), *(('member', m) for m in g['members'])]:
            key = (ns, record['id'])
            if key not in rows:
                continue
            owner, code = rows[key]
            is_group = 'g' in code
            profile = record.get('personProfile', {}) if ns == 'artist' else record
            date = profile.get('birthDate') or ''
            for name in [record.get('name',''), *record.get('aliases', [])]:
                if not isinstance(name, str) or not normalized(name):
                    continue
                if is_group or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', date):
                    buckets['group-name' if is_group else 'name-and-dob', normalized(name),
                            '' if is_group else date].add(':'.join(owner))
            if profile.get('canonicalSourceUrl'):
                buckets['canonical-url', profile['canonicalSourceUrl'], ''].add(':'.join(owner))
    labels = {'artist:'+g['id']: g.get('name', g['id']) for g in bundles}
    labels.update({'member:'+m['id']: g.get('name',g['id'])+' / '+m['name']
                   for g in bundles for m in g['members']})
    duplicates = sorted({(k[0], tuple(sorted(v))) for k,v in buckets.items() if len(v)>1})
    review = dict(held=held, possibleDuplicates=[dict(reason=k, candidates=v, labels=[labels[x] for x in v]) for k,v in duplicates])
    return rows, review


def bootstrap_plan(bundles):
    """Replay the original holds even after a disputed solo date was corrected."""
    snapshot = json.loads((CONFIG.parent/'reports/id-migration.json').read_text(encoding='utf8'))
    # The seed is a historical checkpoint; later discoveries are allocated separately.
    with SEED.open(encoding='utf8') as stream:
        seeds = list(csv.reader(stream, delimiter='\t'))
    keys = {(ns, key) for ns, key, *_ in seeds}
    artists = {key for ns, key in keys if ns == 'artist'} | set(snapshot['held'])
    artists.update(row[4] for row in seeds if row[4] != '-')
    # Retired catalog groups remain part of the immutable historical seed.
    active_ids = {g['id'] for g in bundles}
    retired = [json.loads(p.read_text(encoding='utf8')) for p in sorted((CONFIG/'retired-groups').glob('*.json'))]
    historical = [deepcopy(g) for g in [*bundles, *(g for g in retired if g['id'] not in active_ids)] if g['id'] in artists]
    for g in historical:
        g['members'] = [m for m in g['members'] if ('member', m['id']) in keys]
    original_codes = {(ns, key): parse_id(sid)[0][-1] for ns, key, _, sid, _ in seeds}
    for g in historical:
        for m in g["members"]:
            m["gender"] = original_codes[("member", m["id"])]
    rows, review = plan(historical)
    for gid, old in snapshot['held'].items():
        if old['reason'] != 'birth-date-conflict' or ('artist',gid) not in rows:
            continue
        target, _ = rows.pop(('artist',gid))
        if target != ('member',old['memberIds'][0]):
            raise ValueError('Unexpected change to historical solo link')
        rows[target] = (target, 'u')
        review['held'][gid] = old
    return rows, review


def migrate(bundles, output, seed=SEED, *, initialize=False):
    output, seed = Path(output), Path(seed)
    if output.exists() or (initialize and seed.exists()):
        raise FileExistsError('Refusing to replace ledger or seed')
    rows, review = bootstrap_plan(bundles) if seed == SEED and not initialize else plan(bundles)
    owners = {owner: code for owner, code in rows.values()}
    serials, mapping = Counter(), {}
    aliases = {owner:key[1] for key,(owner,_) in rows.items() if key != owner}
    if initialize:
        for owner, code in sorted(owners.items()):
            serials[code] += 1
            mapping[owner] = (str(uuid4()), f'{code}{serials[code]:08d}')
    else:
        with seed.open(encoding='utf8') as f:
            for ns, legacy, uid, sid, alias in csv.reader(f, delimiter='\t'):
                owner = (ns, legacy)
                code, number = parse_id(sid)
                if alias != aliases.get(owner, "-") or owner in mapping or owners.get(owner) != code or str(UUID(uid)) != uid:
                    raise ValueError(f'Unexpected seed row: {owner}')
                serials[code] = max(serials[code], number)
                mapping[owner] = (uid, sid)
        if mapping.keys() != owners.keys():
            raise ValueError('Registry differs from bootstrap snapshot')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)/'ledger.sqlite'
        ledger = RegistryIds(stage)
        with ledger._connection() as db:
            db.execute('BEGIN IMMEDIATE')
            db.executemany('INSERT INTO sonar_numbers VALUES (?,?)', serials.items())
            db.executemany('INSERT INTO sonar_entities VALUES (?,?)', mapping.values())
            db.executemany('INSERT INTO sonar_history VALUES (?,?)', ((s,u) for u,s in mapping.values()))
            db.executemany('INSERT INTO sonar_legacy VALUES (?,?,?)',
                           ((*key, mapping[owner][0]) for key,(owner,_) in rows.items()))
            if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()!=('ok',):
                raise ValueError('Ledger failed integrity check')
            restored = {(ns,k):(uid,sid) for ns,k,uid,sid in db.execute(
                'SELECT namespace,legacy_id,uid,sonar_id FROM sonar_legacy JOIN sonar_history USING(uid)')}
            if restored != {k:mapping[v[0]] for k,v in rows.items()}:
                raise ValueError('Legacy mapping mismatch')
        if initialize:
            with seed.open('x', encoding='utf8', newline='') as f:
                writer = csv.writer(f, delimiter='\t', lineterminator='\n')
                writer.writerows((*owner,*values,aliases.get(owner, "-")) for owner,values in mapping.items())
        os.link(stage, output)
    review['summary'] = dict(mapped=len(rows), identities=len(mapping), held=len(review['held']),
                             prefixes=dict(Counter(owners.values())), candidates=len(review['possibleDuplicates']))
    return review


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(migrate(load_bundles()[0], args.output), ensure_ascii=False, indent=2))
