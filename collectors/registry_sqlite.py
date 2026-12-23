"""Private SQLite staging for lossless, incremental registry edits.

JSON remains the compatibility input for existing collection and publication code.
Initialize once, edit through stable IDs, validate, then export only dirty bundles.
External JSON changes are conflicts, never silently imported over database edits.
"""
import argparse
import hashlib
from datetime import date
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS registry_groups (
    id TEXT PRIMARY KEY, payload TEXT NOT NULL,
    exported_hash TEXT NOT NULL, dirty INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS registry_delta_base (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registry_delta (
    seq INTEGER PRIMARY KEY CHECK(seq>0), hash TEXT NOT NULL UNIQUE, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registry_members (
    id TEXT PRIMARY KEY, group_id TEXT NOT NULL REFERENCES registry_groups(id),
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS registry_member_group ON registry_members(group_id);
CREATE TABLE IF NOT EXISTS registry_names (
    kind TEXT NOT NULL, id TEXT NOT NULL, name_key TEXT NOT NULL,
    PRIMARY KEY(kind,id,name_key)
);
CREATE INDEX IF NOT EXISTS registry_name_lookup ON registry_names(name_key);
CREATE VIEW IF NOT EXISTS registry_profiles AS
SELECT 'group' AS kind, id, id AS group_id, metadata AS payload FROM registry_bundle_headers
UNION ALL SELECT 'member', id, group_id, payload FROM registry_members
UNION ALL SELECT 'solo', id, id, json_extract(metadata,'$.personProfile')
FROM registry_bundle_headers WHERE json_extract(metadata,'$.artistType')='solo'
AND json_type(metadata,'$.personProfile')='object';
CREATE VIEW IF NOT EXISTS registry_agencies AS
SELECT p.kind,p.id,p.group_id,a.value AS agency_json
FROM registry_profiles p, json_each(p.payload,'$.agencyHistory') a;
CREATE VIEW IF NOT EXISTS registry_sources AS
SELECT p.kind,p.id,p.group_id,s.key AS field,s.value AS source_json
FROM registry_profiles p, json_each(p.payload,'$.profileSources') s;
"""
FIELDS = {
    'group': {'debutDate', 'debutYear', 'groupStatus'},
    'solo-link': {'reviewedMemberId'},
    'group-settings': {'supported', 'defaultSelected', 'collectionEnabled', 'sampleEnabled'},
    'member': {'birthDate', 'birthDatePrecision', 'legalNames', 'nationalities',
               'birthPlace', 'gender', 'membershipHistory'},
    'solo': {'birthDate', 'birthDatePrecision', 'legalNames', 'nationalities',
             'birthPlace', 'gender'},
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value):
        raise ValueError('Invalid registry ID')
    return value


def name_key(value):
    return ' '.join(value.casefold().split())


def connect(path):
    conn = sqlite3.connect(path)
    conn.execute('PRAGMA foreign_keys=ON')
    conn.executescript(SCHEMA)
    from .collection_core import SCHEMA as COLLECTION_SCHEMA
    conn.executescript(COLLECTION_SCHEMA)
    from .registry_roundtrip import ensure_headers
    with conn:ensure_headers(conn)
    from .registry_roundtrip import compact_legacy
    with conn:compact_legacy(conn)
    conn.executescript('DROP VIEW IF EXISTS registry_sources; DROP VIEW IF EXISTS registry_agencies; DROP VIEW IF EXISTS registry_profiles;'+SCHEMA)
    from .activity_index import ensure_index
    ensure_index(conn)
    from .dirty_queue import SCHEMA as DIRTY_SCHEMA
    conn.executescript(DIRTY_SCHEMA)
    from .virtual_relationships import SCHEMA as VIRTUAL_SCHEMA
    conn.executescript(VIRTUAL_SCHEMA)
    from .projects import SCHEMA as PROJECT_SCHEMA, seed_projects
    conn.executescript(PROJECT_SCHEMA)
    with conn:seed_projects(conn)
    return conn


def read_group(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    if safe_id(data['id']) != path.stem:
        raise ValueError(f'Filename and ID disagree: {path.name}')
    return data


def index_group(conn, group):
    gid = safe_id(group['id'])
    conn.execute("DELETE FROM registry_names WHERE kind='group' AND id=?", (gid,))
    conn.execute("""DELETE FROM registry_names WHERE kind='member' AND id IN
                 (SELECT id FROM registry_members WHERE group_id=?)""", (gid,))
    conn.execute('DELETE FROM registry_members WHERE group_id=?', (gid,))
    def names(kind, record):
        values = {name_key(n) for n in [record['name'], *record.get('aliases', [])]}
        conn.executemany('INSERT INTO registry_names VALUES (?,?,?)',
                         [(kind, record['id'], n) for n in sorted(values) if n])
    names('group', group)
    for member in group['members']:
        mid = safe_id(member['id'])
        if member['groupId'] != gid:
            raise ValueError(f'Member owner mismatch: {mid}')
        conn.execute('INSERT INTO registry_members VALUES (?,?,?)',
                     (mid, gid, canonical(member)))
        names('member', member)
    from .activity_index import index_bundle
    index_bundle(conn, group)
    from .registry_roundtrip import refresh_header
    refresh_header(conn,group)


def initialize(conn, directory):
    """One-shot import; repeated identical inputs do nothing, drift is rejected."""
    groups = {p.stem: read_group(p) for p in sorted(Path(directory).glob('*.json'))}
    if not groups:
        raise ValueError('No group JSON files found')
    incoming = {gid: fingerprint(group) for gid, group in groups.items()}
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        existing = dict(conn.execute('SELECT id,exported_hash FROM registry_groups'))
        if existing:
            if existing != incoming:
                raise ValueError('JSON changed since initialization/export; reconcile explicitly')
            return 0
        for gid, group in groups.items():
            conn.execute('INSERT INTO registry_groups VALUES (?,?,?,0)',
                         (gid, '{}', incoming[gid]))
            index_group(conn, group)
        conn.execute('INSERT INTO registry_delta_base VALUES (1,?)', (fingerprint(incoming),))
    return len(groups)


def get_group(conn, gid):
    from .registry_roundtrip import reconstruct_split
    return reconstruct_split(conn,gid)


def lookup(conn, name):
    """Exact normalized name/alias lookup; multiple matches are never merged."""
    return conn.execute('SELECT kind,id FROM registry_names WHERE name_key=? ORDER BY kind,id',
                        (name_key(name),)).fetchall()


def delta_base(conn):
    row = conn.execute('SELECT hash FROM registry_delta_base WHERE singleton=1').fetchone()
    if row:
        return row[0]
    # Upgrade a clean legacy database without pretending to reconstruct old edits.
    rows = conn.execute('SELECT id,payload,exported_hash,dirty FROM registry_groups').fetchall()
    if not rows:
        raise ValueError('Registry not initialized')
    if any(dirty or fingerprint(get_group(conn,gid)) != exported for gid, payload, exported, dirty in rows):
        raise ValueError('Legacy database has unlogged changes; resolve before creating delta baseline')
    base = fingerprint({gid: exported for gid, _, exported, _ in rows})
    conn.execute('INSERT INTO registry_delta_base VALUES (1,?)', (base,))
    return base


def delta_head(conn, base):
    row = conn.execute('SELECT seq,hash FROM registry_delta ORDER BY seq DESC LIMIT 1').fetchone()
    return row or (0, base)


def delta_hash_at(conn, seq, base):
    if seq == 0:
        return base
    row = conn.execute('SELECT hash FROM registry_delta WHERE seq=?', (seq,)).fetchone()
    if row is None:
        raise ValueError('Missing delta cursor')
    return row[0]


def validate_change(kind, field, source):
    if field not in FIELDS.get(kind, set()):
        raise ValueError('Field is not supported for metadata edits')
    if not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source[k] for k in
            ('sourceUrl', 'sourceType', 'checkedAt')):
        raise ValueError('Source URL, type and check date are required')
    url = urlsplit(source['sourceUrl'])
    if url.scheme != 'https' or not url.hostname or url.username or url.password:
        raise ValueError('Source must be a valid HTTPS URL')
    date.fromisoformat(source['checkedAt'])


def prepare_change(conn, kind, entity_id, field, value, source, operation):
    """Prepare deterministic metadata patch without writing anything."""
    validate_change(kind, field, source)
    if operation not in ('set-field', 'remove-field'):
        raise ValueError('Unsupported delta operation')
    if kind == 'member':
        row = conn.execute('SELECT group_id FROM registry_members WHERE id=?', (entity_id,)).fetchone()
        if row is None:
            raise KeyError(entity_id)
        gid = row[0]
    else:
        gid = entity_id
    group = get_group(conn, gid)
    if kind == 'group-settings' and (operation != 'set-field' or type(value) is not bool):
        raise ValueError('Group settings require a boolean value')
    before = fingerprint(group)
    if kind == 'member':
        record = next(m for m in group['members'] if m['id'] == entity_id)
    elif kind == 'solo-link':
        if group.get('artistType')!='solo':raise ValueError('Not a solo profile')
        record=group
    elif kind == 'solo':
        if group.get('artistType') != 'solo':
            raise ValueError('Not a solo profile')
        if operation == 'remove-field' and 'personProfile' not in group:
            return None
        record = group.setdefault('personProfile', {})
    else:
        record = group
    sources = record.get('profileSources', {})
    old = {'present': field in record, 'value': record.get(field),
           'sourcePresent': field in sources, 'source': sources.get(field)}
    if operation == 'set-field':
        record[field] = value
        record.setdefault('profileSources', {})[field] = source
    else:
        record.pop(field, None)
        sources.pop(field, None)
    after = fingerprint(group)
    if before == after:
        return None
    body = {'operation': operation, 'kind': kind, 'entityId': entity_id,
            'groupId': gid, 'field': field, 'old': old,
            'value': value, 'source': source, 'before': before, 'after': after}
    return body, group


def persist_change(conn, body, group, seq, previous):
    from .dirty_queue import dependencies, enqueue
    affected=dependencies(conn,group['id'])
    event = {**body, 'seq': seq, 'previous': previous}
    digest = fingerprint(event)
    conn.execute('UPDATE registry_groups SET payload=?,dirty=1 WHERE id=?',
                 ('{}', group['id']))
    index_group(conn, group)
    for kind,entity_id in affected | dependencies(conn,group['id']):
        enqueue(conn,kind,entity_id,seq)
    conn.execute('INSERT INTO registry_delta VALUES (?,?,?)', (seq, digest, canonical(event)))
    return {**event, 'hash': digest}


def mutate(conn, kind, entity_id, field, value, source, operation):
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        base = delta_base(conn)
        prepared = prepare_change(conn, kind, entity_id, field, value, source, operation)
        if prepared is None:
            return False
        body, group = prepared
        seq, previous = delta_head(conn, base)
        persist_change(conn, body, group, seq + 1, previous)
    return True


def edit(conn, kind, entity_id, field, value, source):
    """Atomically edit a sourced field and append its delta."""
    return mutate(conn, kind, entity_id, field, value, source, 'set-field')


def delete_field(conn, kind, entity_id, field, source):
    """Remove a metadata assertion, recording its previous value and source."""
    return mutate(conn, kind, entity_id, field, None, source, 'remove-field')


def delta_since(conn, after=0, limit=None):
    """Export ordered changes strictly after the specified revision cursor."""
    if type(after) is not int or after < 0:
        raise ValueError('Invalid delta cursor')
    if limit is not None and (type(limit) is not int or limit<1):
        raise ValueError('Invalid delta limit')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        base = delta_base(conn)
        anchor = delta_hash_at(conn, after, base)
        query='SELECT hash,payload FROM registry_delta WHERE seq>? ORDER BY seq'
        params=(after,)
        if limit is not None:
            query+=' LIMIT ?'
            params+=(limit,)
        events = [{**json.loads(payload), 'hash': digest} for digest, payload in
                  conn.execute(query,params)]
        return {'schemaVersion': 1, 'baseline': base, 'after': after,
                'anchor': anchor, 'events': events}


def replay_delta(conn, document):
    """All-or-nothing replay; reject wrong base, gaps, divergence, or tampering."""
    if not isinstance(document, dict) or document.get('schemaVersion') != 1:
        raise ValueError('Unsupported delta document')
    after = document.get('after')
    events = document.get('events')
    if type(after) is not int or after < 0 or not isinstance(events, list):
        raise ValueError('Invalid delta document')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        base = delta_base(conn)
        if base != document.get('baseline'):
            raise ValueError('Delta baseline mismatch')
        previous = delta_hash_at(conn, after, base)
        if previous != document.get('anchor'):
            raise ValueError('Delta anchor mismatch')
        applied = 0
        for seq, event in enumerate(events, after + 1):
            if not isinstance(event, dict):
                raise ValueError('Invalid delta event')
            digest = event.get('hash')
            raw = {key: val for key, val in event.items() if key != 'hash'}
            if raw.get('seq') != seq or raw.get('previous') != previous or fingerprint(raw) != digest:
                raise ValueError('Delta sequence or hash mismatch')
            existing = conn.execute('SELECT hash FROM registry_delta WHERE seq=?', (seq,)).fetchone()
            if existing:
                if existing[0] != digest:
                    raise ValueError('Conflicting delta history')
            else:
                if delta_head(conn, base) != (seq-1, previous):
                    raise ValueError('Delta gap')
                prepared = prepare_change(conn, raw['kind'], raw['entityId'], raw['field'],
                                          raw['value'], raw['source'], raw['operation'])
                if prepared is None:
                    raise ValueError('Delta expected a real change')
                body, group = prepared
                if {**body, 'seq': seq, 'previous': previous} != raw:
                    raise ValueError('Delta before/after data mismatch')
                persist_change(conn, body, group, seq, previous)
                applied += 1
            previous = digest
        return applied


def export_dirty(conn, directory, validate_groups):
    """Validate the full catalog before changing files; reject external edits.

    A crash after a file replacement is retryable: matching target content is
    accepted without another write. Unrelated files are not touched.
    """
    directory = Path(directory)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        rows = conn.execute('SELECT id,payload,exported_hash,dirty FROM registry_groups ORDER BY id').fetchall()
        if not rows:
            raise ValueError('Registry not initialized')
        if {p.stem for p in directory.glob('*.json')} != {r[0] for r in rows}:
            raise ValueError('Group file set changed; reconcile explicitly')
        pending = []
        for gid, payload, old, dirty in rows:
            group = get_group(conn,gid)
            target = directory / (gid + '.json')
            current = fingerprint(read_group(target))
            new = fingerprint(group)
            if current != old and not (dirty and current == new):
                raise ValueError(f'External JSON edit conflicts with database: {gid}')
            if dirty:
                pending.append((gid, group, target, current, new))
        validate_groups([get_group(conn,row[0]) for row in rows])
        written = []
        for gid, group, target, current, new in pending:
            if current != new:
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory,
                                                 prefix=gid+'.', suffix='.tmp', delete=False) as f:
                    tmp = Path(f.name)
                    try:
                        f.write(json.dumps(group, ensure_ascii=False, indent=2) + '\n')
                    except BaseException:
                        tmp.unlink(missing_ok=True)
                        raise
                try:
                    tmp.chmod(target.stat().st_mode & 0o777)
                    tmp.replace(target)
                finally:
                    tmp.unlink(missing_ok=True)
                written.append(gid)
            conn.execute('UPDATE registry_groups SET exported_hash=?,dirty=0 WHERE id=?',
                         (new, gid))
        return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--config', type=Path, default=Path('config'))
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('init')
    sub.add_parser('export')
    sub.add_parser('bootstrap-collection')
    verify = sub.add_parser('verify-dirty')
    verify.add_argument('--limit',type=int,default=100)
    delta = sub.add_parser('delta-export')
    delta.add_argument('--after', type=int, default=0)
    replay = sub.add_parser('delta-replay')
    replay.add_argument('file', type=Path)
    remove = sub.add_parser('remove-field')
    remove.add_argument('kind', choices=FIELDS)
    remove.add_argument('id')
    remove.add_argument('field')
    remove.add_argument('source', type=json.loads)
    unified_edit = sub.add_parser('entity-edit')
    unified_edit.add_argument('kind', choices=('person','group'))
    unified_edit.add_argument('id')
    unified_edit.add_argument('field')
    unified_edit.add_argument('value', type=json.loads)
    unified_edit.add_argument('source', type=json.loads)
    entity = sub.add_parser('entity')
    entity.add_argument('kind', choices=('person','group'))
    entity.add_argument('id')
    search = sub.add_parser('search')
    search.add_argument('name')
    person = sub.add_parser('person-search')
    person.add_argument('name')
    person.add_argument('--birth-date')
    career = sub.add_parser('person-activities')
    career.add_argument('id')
    roster = sub.add_parser('group-people')
    roster.add_argument('id')
    birth = sub.add_parser('birth-search')
    birth.add_argument('date')
    change = sub.add_parser('edit')
    change.add_argument('kind', choices=FIELDS)
    change.add_argument('id')
    change.add_argument('field')
    change.add_argument('value', type=json.loads)
    change.add_argument('source', type=json.loads)
    args = parser.parse_args()
    from .registry import load_bundles, read, validate
    conn = connect(args.db)
    try:
        if args.command == 'init':
            load_bundles(args.config)
            result = {'imported': initialize(conn, args.config / 'groups')}
        elif args.command == 'bootstrap-collection':
            from datetime import datetime,timezone
            from .collection_bootstrap import bootstrap
            result=bootstrap(conn,datetime.now(timezone.utc))
        elif args.command == 'verify-dirty':
            from .dirty_verification import process
            result=process(conn,args.limit)
        elif args.command == 'entity-edit':
            from .unified_registry import edit_entity
            result={'changedRecords':edit_entity(conn,args.kind,args.id,args.field,args.value,args.source)}
        elif args.command == 'entity':
            from .unified_registry import get_entity
            result=get_entity(conn,args.kind,args.id)
        elif args.command == 'search':
            result = lookup(conn, args.name)
        elif args.command in ('person-search','person-activities','group-people','birth-search'):
            from .activity_index import person_candidates, activities, group_people, find_by_birth
            if args.command == 'person-search':result=person_candidates(conn,args.name,args.birth_date)
            elif args.command == 'person-activities':result=activities(conn,args.id)
            elif args.command == 'group-people':result=group_people(conn,args.id)
            else:result=find_by_birth(conn,args.date)
        elif args.command == 'edit':
            result = {'changed': edit(conn, args.kind, args.id, args.field, args.value, args.source)}
        elif args.command == 'remove-field':
            result = {'changed': delete_field(conn, args.kind, args.id, args.field, args.source)}
        elif args.command == 'delta-export':
            result = delta_since(conn, args.after)
        elif args.command == 'delta-replay':
            result = {'applied': replay_delta(conn, read(args.file))}
        else:
            shared = read(args.config / 'channels.json')
            taxonomy = read(args.config / 'taxonomy.json')
            result = {'written': export_dirty(conn, args.config / 'groups',
                                              lambda groups: validate(groups, shared, taxonomy))}
        print(json.dumps(result, ensure_ascii=False))
    finally:
        conn.close()


if __name__ == '__main__':
    main()
