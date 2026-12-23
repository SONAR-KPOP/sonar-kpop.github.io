"""Cheap checks first. A cached decision is never independent identity evidence."""
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

from .registry import CONFIG

VERSION = 1


def norm(value):
    return ''.join(unicodedata.normalize('NFKC', value).casefold().split())


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def member_conflict(member, facts):
    a, b = member.get('birthDate'), facts.get('birthDate')
    return bool(a and b and not (a.startswith(b) or b.startswith(a)))


def aliases(row):
    return sorted({norm(s) for s in [row['name'], row.get('nameEn'), row.get('nameKo'),
                                     *row.get('aliases', [])] if s})


def birth_source(profile):
    src = profile.get('profileSources', {}).get('birthDate') or {}
    return unquote(src.get('sourceUrl') or '').split('#')[0].rstrip('/')


def extract(text):
    from .profile_enrichment import extracted_dates, profile_rows, usable_profile
    if not usable_profile('', text, True):
        return {'invalid': True}
    groups = set()
    for label, cells in profile_rows(text):
        if norm(label) not in ('소속그룹','그룹경력','이전소속그룹','소속유닛'):
            continue
        for cell in cells:
            groups.update(norm(tag.get_text(strip=True)) for tag in cell.find_all('a'))
            groups.update(norm(name) for name in re.split(r'[,/·|→\n]', cell.get_text(' ', strip=True)))
    return dict(extracted_dates(text, True), groups=sorted(groups - {''}))


class Validator:
    def __init__(self, path, bundles):
        self.path = Path(path)
        self.rules = json.loads((CONFIG/'profile-decisions.json').read_text(encoding='utf8'))
        self.groups = {g['id']: aliases(g) for g in bundles if g.get('artistType') != 'solo'}
        self.members = {m['id']: m for g in bundles for m in g.get('members', [])}
        self.claims = defaultdict(set)
        for artist in bundles:
            if artist.get('artistType') == 'solo':
                for name in aliases(artist):
                    self.claims[name].add(artist['id'])
        self.stats = Counter()
        self.hashes = {}

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS evidence(hash TEXT, version INTEGER, facts TEXT,
            PRIMARY KEY(hash,version));
        CREATE TABLE IF NOT EXISTS approved_fields(hash TEXT, version INTEGER, fields TEXT,
            PRIMARY KEY(hash,version));
        CREATE TABLE IF NOT EXISTS decisions(
            artist TEXT, title TEXT, fingerprint TEXT, body_hash TEXT, version INTEGER,
            decision TEXT, reason TEXT, checked TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(artist,title,fingerprint));
        """)
        return self

    def __exit__(self, *args):
        try:
            self.db.__exit__(*args)
        finally:
            self.db.close()

    def context(self, artist):
        rule = self.rules.get(artist['id'], {})
        links = artist.get('relatedMemberIds', [])
        members = [self.members[k] for k in links if k in self.members]
        def names(ids):
            return sorted({name for gid in ids for name in self.groups.get(gid, [])})
        profile = artist.get('personProfile', {})
        return dict(rule=rule, names=aliases(artist), links=links,
                    ambiguous=[name for name in aliases(artist) if len(self.claims[name]) > 1],
                    groups=names(artist.get('relatedGroupIds', [])),
                    excluded=names(rule.get('excludedGroups', [])),
                    dates=[(m.get('birthDate'), birth_source(m)) for m in [*members, profile]],
                    complete=len(links)==len(members), debut=artist.get('debutYear'))

    def judge(self, title, text, body_hash, ctx):
        rule = ctx['rule']
        if norm(title) in {norm(s) for s in rule.get('reject', [])}:
            return 'REJECT', 'rejected-source'
        if title.startswith(('분류:', '틀:', '파일:')):
            return 'REJECT', 'non-person'
        cached = self.db.execute('SELECT facts FROM evidence WHERE hash=? AND version=?',
                                 (body_hash, VERSION)).fetchone()
        if cached:
            facts = json.loads(cached[0])
            self.stats['evidenceHits'] += 1
        else:
            facts = extract(text)
            self.stats['parsed'] += 1
            self.db.execute('INSERT OR IGNORE INTO evidence VALUES (?,?,?)',
                            (body_hash, VERSION, json.dumps(facts)))
        if facts.get('invalid'):
            return 'REJECT', 'not-person-profile'
        groups = set(facts['groups'])
        if groups.intersection(ctx['excluded']):
            return 'REJECT', 'excluded-group'
        born = facts['birthDate']
        if not born:
            return 'REVIEW', 'birth-date-missing-or-ambiguous'
        if facts['debutDate'] and born > facts['debutDate']:
            return 'REJECT', 'birth-after-debut'
        if ctx['debut'] and ctx['debut'] - int(born[:4]) < 6:
            return 'REVIEW', 'check-debut-age'
        url = 'https://namu.wiki/w/' + title
        independent = False
        for dob, source in ctx['dates']:
            if source == url and member_conflict({'birthDate':dob}, facts):
                return 'REVIEW', 'source-date-changed'
            if source == url or any(source == 'https://namu.wiki/w/'+s for s in rule.get('reject', [])):
                continue
            if member_conflict({'birthDate':dob}, facts):
                return 'REJECT', 'birth-date-conflict'
            if dob == born and source and not source.startswith('https://namu.wiki/'):
                independent = True
        if not ctx['complete'] or len(ctx['links']) > 1:
            return 'REVIEW', 'ambiguous-member-link'
        base = norm(re.sub(r'\([^)]*\)$','',title))
        if base in ctx['ambiguous']:
            return 'REVIEW', 'shared-artist-alias'
        if base not in ctx['names']:
            return 'REVIEW', 'unconfirmed-alias'
        if groups.intersection(ctx['groups']):
            return 'MATCH', 'name-and-reverse-membership'
        if independent and not ctx['groups']:
            return 'MATCH', 'name-and-independent-birth-date'
        return 'REVIEW', 'insufficient-identity-evidence'

    def fields(self, title, text):
        from .profile_enrichment import agency_candidates
        key = (self.hashes[title][1], VERSION)
        row = self.db.execute('SELECT fields FROM approved_fields WHERE hash=? AND version=?', key).fetchone()
        if row:
            self.stats['fieldHits'] += 1
            return json.loads(row[0])
        facts = self.db.execute('SELECT facts FROM evidence WHERE hash=? AND version=?', key).fetchone()
        values = dict(dates=json.loads(facts[0]), agencies=agency_candidates(text))
        self.db.execute('INSERT OR IGNORE INTO approved_fields VALUES (?,?,?)', (*key, json.dumps(values)))
        return values

    def select(self, artist, docs, titles):
        ctx = self.context(artist)
        checks = []
        for title in sorted(set(titles)):
            text = docs[title]
            if title not in self.hashes or self.hashes[title][0] is not text:
                self.hashes[title] = (text, hashlib.sha256(text.encode()).hexdigest())
            body = self.hashes[title][1]
            key = (artist['id'], title, digest([VERSION, ctx, body]))
            row = self.db.execute('SELECT decision,reason FROM decisions WHERE artist=? AND title=? AND fingerprint=?', key).fetchone()
            if row:
                decision, reason = row
                self.stats['cacheHits'] += 1
            else:
                decision, reason = self.judge(title, text, body, ctx)
                self.db.execute('INSERT OR IGNORE INTO decisions(artist,title,fingerprint,body_hash,version,decision,reason) VALUES (?,?,?,?,?,?,?)',
                                (*key, body, VERSION, decision, reason))
                self.stats['evaluated'] += 1
            checks.append(dict(title=title, decision=decision, reason=reason, cached=bool(row)))
        matches = [c for c in checks if c['decision']=='MATCH']
        if len(matches)==1:
            result = dict(decision='MATCH', title=matches[0]['title'], reason=matches[0]['reason'])
        elif matches or any(c['decision']=='REVIEW' for c in checks):
            result = dict(decision='REVIEW', reason='ambiguous-or-insufficient')
        else:
            result = dict(decision='NIL' if checks else 'UNKNOWN', reason='no-valid-candidate')
        self.stats[result['decision']] += 1
        rejected = {norm(t) for t in ctx['rule'].get('reject', [])}
        rejected.update(norm(c['title']) for c in checks if c['decision']=='REJECT')
        flagged = []
        for path, record in [('',artist), ('personProfile.',artist.get('personProfile',{}))]:
            for field, src in record.get('profileSources', {}).items():
                if not isinstance(src, dict):
                    continue
                url = unquote(src.get('sourceUrl') or '').split('#')[0]
                if url.startswith('https://namu.wiki/w/') and norm(url.split('/w/',1)[1]) in rejected:
                    flagged.append(path+field)
        return dict(result, candidates=checks, suspectFields=sorted(flagged))
