"""Opt-in SONAR identity ledger. Never rewrites legacy registry files."""
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4


class Identity(NamedTuple):
    uid: str
    sonar_id: str


def prefix(kind, gender, virtual):
    if kind not in ('group', 'person') or type(virtual) is not bool:
        raise ValueError('Explicit entity kind and virtual flag required')
    if gender not in ('m', 'f', 'u') and not (kind == 'group' and gender == 'c'):
        raise ValueError('Invalid gender for entity kind')
    return ('v' if virtual else '') + ('g' if kind == 'group' else '') + gender


def parse_id(value):
    match = re.fullmatch(r'(v?(?:g[mfcu]|[mfu]))([0-9]{8})', value) if isinstance(value, str) else None
    if not match or not int(match[2]):
        raise ValueError('Invalid SONAR ID')
    return match[1], int(match[2])


_SCHEMA = """
CREATE TABLE IF NOT EXISTS sonar_numbers(
    prefix TEXT PRIMARY KEY, last_number INTEGER NOT NULL CHECK(last_number BETWEEN 1 AND 99999999)
);
CREATE TABLE IF NOT EXISTS sonar_entities(
    uid TEXT PRIMARY KEY, current_id TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS sonar_history(
    sonar_id TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES sonar_entities(uid)
);
CREATE TABLE IF NOT EXISTS sonar_person_links(
    namespace TEXT NOT NULL, legacy_id TEXT NOT NULL, uid TEXT NOT NULL REFERENCES sonar_entities(uid),
    PRIMARY KEY(namespace,legacy_id)
);
CREATE TABLE IF NOT EXISTS sonar_legacy(
    namespace TEXT NOT NULL, legacy_id TEXT NOT NULL, uid TEXT NOT NULL REFERENCES sonar_entities(uid),
    PRIMARY KEY(namespace,legacy_id), UNIQUE(uid,namespace)
);
"""


def _lookup(db, key):
    row = db.execute("""SELECT uid,current_id FROM sonar_legacy JOIN sonar_entities USING(uid)
                        WHERE namespace=? AND legacy_id=?""", key).fetchone()
    return Identity(*row) if row else None


def _next(db, code):
    row = db.execute("""INSERT INTO sonar_numbers VALUES (?,1)
        ON CONFLICT(prefix) DO UPDATE SET last_number=last_number+1
        WHERE last_number<99999999 RETURNING last_number""", (code,)).fetchone()
    if not row:
        raise OverflowError(f'No SONAR IDs left for {code}')
    return f'{code}{row[0]:08d}'


class RegistryIds:
    """One shared, persistent SQLite ledger for all writers of a registry."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        with self._connection() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connection(self):
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('PRAGMA foreign_keys=ON')
            yield db

    def lookup(self, namespace, legacy_id):
        with self._connection() as db:
            return _lookup(db, (namespace, legacy_id))

    def person(self, namespace, legacy_id):
        """Return the reviewed identity while lookup() preserves the original record."""
        with self._connection() as db:
            key = (namespace, legacy_id)
            row = db.execute("""SELECT uid,current_id FROM sonar_person_links JOIN sonar_entities USING(uid)
                                WHERE namespace=? AND legacy_id=?""", key).fetchone()
            return Identity(*row) if row else _lookup(db, key)

    def resolve(self, sonar_id):
        parse_id(sonar_id)
        with self._connection() as db:
            row = db.execute("""SELECT uid,current_id FROM sonar_history JOIN sonar_entities USING(uid)
                                WHERE sonar_id=?""", (sonar_id,)).fetchone()
            return Identity(*row) if row else None

    def member(self, member_id, *, virtual, gender='u'):
        return self._issue([('member', member_id)], prefix('person', gender, virtual))

    def artist(self, bundle, *, virtual):
        kind = bundle.get('artistType', 'group')
        if kind not in ('group', 'duo', 'solo'):
            raise ValueError('Unknown artist type')
        codes = {'girl': 'f', 'boy': 'm', 'mixed': 'c', 'unknown': 'u', None: 'u'}
        gender = codes.get(bundle.get('gender'))
        keys = [('artist', bundle['id'])]
        links = bundle.get('relatedMemberIds', [])
        if not isinstance(links, list) or len(links) > 1 or (links and kind != 'solo'):
            raise ValueError('Review ambiguous member links before issuing an ID')
        if links:
            keys.append(('member', links[0]))
        return self._issue(keys, prefix('person' if kind == 'solo' else 'group', gender, virtual))

    def _issue(self, keys, code):
        for _, key in keys:
            if not isinstance(key, str) or not key or key != key.strip():
                raise ValueError('Invalid legacy ID')
        with self._connection() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = {key: _lookup(db, key) for key in keys}
            found = set(existing.values()) - {None}
            if len(found) > 1:
                raise ValueError('Existing identities disagree. Review required')
            current = next(iter(found), None)
            if current:
                for key, prior in existing.items():
                    if not prior and db.execute(
                        'SELECT 1 FROM sonar_legacy WHERE uid=? AND namespace=?',
                        (current.uid, key[0])
                    ).fetchone():
                        raise ValueError('Different legacy ID already linked. Review required')
                old, _ = parse_id(current.sonar_id)
                if old[:-1] != code[:-1] or (old[-1] != 'u' and code[-1] not in ('u', old[-1])):
                    raise ValueError('Conflicting identity classification')
            if not current or (old.endswith('u') and not code.endswith('u')):
                new_id = _next(db, code)
                if current:
                    uid = current.uid
                    db.execute('UPDATE sonar_entities SET current_id=? WHERE uid=?', (new_id, uid))
                else:
                    uid = str(uuid4())
                    db.execute('INSERT INTO sonar_entities VALUES (?,?)', (uid, new_id))
                db.execute('INSERT INTO sonar_history VALUES (?,?)', (new_id, uid))
                current = Identity(uid, new_id)
            for key, prior in existing.items():
                if not prior:
                    db.execute('INSERT INTO sonar_legacy VALUES (?,?,?)', (*key, current.uid))
            return current
