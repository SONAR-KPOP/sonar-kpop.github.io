"""Indexed compatibility projection; never merges unverified identities."""
import json
import unicodedata
from .registry_names import legal_strings
from .person_identity import stage_names
from .virtual_policy import is_virtual, fictional_profile

SCHEMA = """
CREATE TABLE IF NOT EXISTS activity_index (
 owner_id TEXT NOT NULL, person_id TEXT NOT NULL, artist_id TEXT NOT NULL,
 kind TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT NOT NULL,
 PRIMARY KEY(owner_id,person_id,artist_id,kind,evidence)
);
CREATE INDEX IF NOT EXISTS activity_person ON activity_index(person_id);
CREATE INDEX IF NOT EXISTS activity_artist ON activity_index(artist_id);
CREATE TABLE IF NOT EXISTS person_search (
 owner_id TEXT NOT NULL, person_id TEXT NOT NULL, name_key TEXT NOT NULL,
 birth_date TEXT, PRIMARY KEY(owner_id,person_id,name_key)
);
CREATE INDEX IF NOT EXISTS person_name ON person_search(name_key);
CREATE INDEX IF NOT EXISTS person_birth ON person_search(birth_date);
CREATE TABLE IF NOT EXISTS registry_members (
 id TEXT PRIMARY KEY, group_id TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS person_profile_storage (
 owner_id TEXT NOT NULL, person_id TEXT NOT NULL, legacy_id TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY(owner_id,legacy_id)
);
CREATE INDEX IF NOT EXISTS person_profile_id ON person_profile_storage(person_id);
CREATE VIEW IF NOT EXISTS person_profiles AS
 SELECT p.owner_id,p.person_id,p.legacy_id,CASE WHEN p.payload='' THEN m.payload ELSE p.payload END AS payload
 FROM person_profile_storage p LEFT JOIN registry_members m ON m.id=p.legacy_id AND m.group_id=p.owner_id;
CREATE TRIGGER IF NOT EXISTS person_profiles_insert INSTEAD OF INSERT ON person_profiles
 BEGIN
 INSERT INTO person_profile_storage(owner_id,person_id,legacy_id,payload)
 VALUES(NEW.owner_id,NEW.person_id,NEW.legacy_id,NEW.payload);
 END;

CREATE TABLE IF NOT EXISTS unified_groups (
 id TEXT PRIMARY KEY, name TEXT, names TEXT NOT NULL,
 type TEXT, activities TEXT NOT NULL, agencies TEXT NOT NULL,
 profile TEXT NOT NULL, status TEXT, verification TEXT NOT NULL, updated_at TEXT
);

CREATE TABLE IF NOT EXISTS group_entity_storage (
 group_id TEXT PRIMARY KEY, payload TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS group_entities AS
 SELECT s.group_id,CASE WHEN s.payload='' THEN u.profile ELSE s.payload END AS payload
 FROM group_entity_storage s LEFT JOIN unified_groups u ON u.id=s.group_id;
CREATE TRIGGER IF NOT EXISTS group_entities_insert INSTEAD OF INSERT ON group_entities
 BEGIN INSERT INTO group_entity_storage VALUES(NEW.group_id,NEW.payload); END;
CREATE TABLE IF NOT EXISTS person_kinds (owner_id TEXT NOT NULL, person_id TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(owner_id,person_id));
CREATE INDEX IF NOT EXISTS person_kind_lookup ON person_kinds(person_id);
CREATE TABLE IF NOT EXISTS activity_index_version (version INTEGER PRIMARY KEY);
"""
def normalize(name):
    return ' '.join(unicodedata.normalize('NFKC',name).casefold().split())

def index_bundle(conn,g):
    from .person_unified import SCHEMA as UNIFIED_SCHEMA, refresh_person
    from .group_unified import refresh_group
    gid=g['id']
    refresh_group(conn,g)
    affected={r[0] for r in conn.execute('SELECT person_id FROM person_profiles WHERE owner_id=? UNION SELECT person_id FROM activity_index WHERE owner_id=?',(gid,gid))}
    conn.execute('DELETE FROM person_kinds WHERE owner_id=?',(gid,))
    conn.execute('DELETE FROM activity_index WHERE owner_id=?',(gid,))
    conn.execute('DELETE FROM person_search WHERE owner_id=?',(gid,))
    conn.execute('DELETE FROM person_profile_storage WHERE owner_id=?',(gid,))
    conn.execute('DELETE FROM group_entity_storage WHERE group_id=?',(gid,))
    if g.get('artistType')!='solo':
        conn.execute('INSERT INTO group_entity_storage VALUES (?,?)',(gid,''))
    def activity(pid,aid,kind,status,evidence):
        conn.execute('INSERT OR IGNORE INTO activity_index VALUES (?,?,?,?,?,?)',
          (gid,pid,aid,kind,status or 'unknown',json.dumps(evidence,ensure_ascii=False,sort_keys=True)))
    def person(pid,record,legacy_id):
        virtual=is_virtual(g,record)
        if virtual:
            fictional=fictional_profile(record)
            record={**{k:v for k,v in record.items() if k not in fictional},'isVirtual':True,'fictionalProfile':fictional}
        original=conn.execute('SELECT payload FROM registry_members WHERE id=? AND group_id=?',(legacy_id,gid)).fetchone()
        payload='' if original and json.loads(original[0])==record else json.dumps(record,ensure_ascii=False)
        conn.execute('INSERT INTO person_profile_storage VALUES (?,?,?,?)',(gid,pid,legacy_id,payload))
        conn.execute('INSERT OR IGNORE INTO person_kinds VALUES (?,?,?)',(gid,pid,'virtual' if virtual else 'real'))
        names=set(stage_names(record)) | (set() if virtual else set(legal_strings(record)))
        if record.get('name'):names.add(record['name'])
        for n in names:
            if isinstance(n,str) and normalize(n):
                conn.execute('INSERT OR IGNORE INTO person_search VALUES (?,?,?,?)',(gid,pid,normalize(n),None if virtual else record.get('birthDate')))
    for m in g.get('members',[]):
        pid=m['id']
        person(pid,m,pid)
        activity(pid,gid,'group','unknown',{'origin':'owner'})
        for h in m.get('membershipHistory',[]):
            if h.get('groupId'):activity(pid,h['groupId'],'group',h.get('status'),h)
    if g.get('artistType')=='solo':
        pid=g.get('reviewedMemberId') or gid
        person(pid,{**g.get('personProfile',{}),'name':g.get('name'),'aliases':g.get('aliases',[])},gid)
        activity(pid,gid,'solo','unknown',{'origin':'solo','reviewedMemberId':g.get('reviewedMemberId')})
    for e in (g.get('memberRoster') or {}).get('entrySources',[]):
        if e.get('memberId'):activity(e['memberId'],gid,'group',e.get('status'),e)

    affected.update(r[0] for r in conn.execute('SELECT person_id FROM person_profiles WHERE owner_id=? UNION SELECT person_id FROM activity_index WHERE owner_id=?',(gid,gid)))
    for pid in sorted(affected):refresh_person(conn,pid)

def ensure_index(conn):
    from .person_unified import SCHEMA as UNIFIED_SCHEMA, refresh_all
    from .group_unified import SCHEMA as GROUP_SCHEMA
    # Old projection is rebuildable from canonical bundles.
    with conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='person_profiles' AND type='table'").fetchone():
            conn.execute('DROP TABLE person_profiles')
            conn.execute('DELETE FROM activity_index_version')
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='group_entities' AND type='table'").fetchone():
            conn.execute('DROP TABLE group_entities')
            conn.execute('DELETE FROM activity_index_version')
    conn.executescript(UNIFIED_SCHEMA+GROUP_SCHEMA+SCHEMA)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('SELECT 1 FROM activity_index_version WHERE version=10').fetchone():return
        conn.execute('DELETE FROM person_kinds')
        conn.execute('DELETE FROM activity_index')
        conn.execute('DELETE FROM person_search')
        conn.execute('DELETE FROM person_profile_storage')
        conn.execute('DELETE FROM group_entity_storage')
        conn.execute('DELETE FROM unified_groups')
        from .registry_roundtrip import reconstruct_split
        for (gid,) in conn.execute('SELECT id FROM registry_groups'):
            index_bundle(conn,reconstruct_split(conn,gid))
        refresh_all(conn)
        conn.execute('INSERT INTO activity_index_version VALUES (10)')

def find_people(conn,name):
    return conn.execute('SELECT DISTINCT person_id,birth_date FROM person_search WHERE name_key=? ORDER BY person_id,birth_date',(normalize(name),)).fetchall()

def activities(conn,person_id):
    return conn.execute('SELECT DISTINCT artist_id,kind,status FROM activity_index WHERE person_id=? ORDER BY artist_id,kind,status',(person_id,)).fetchall()

def find_by_birth(conn,birth_date):
    return [r[0] for r in conn.execute('SELECT DISTINCT person_id FROM person_search WHERE birth_date=? ORDER BY person_id',(birth_date,))]

def group_people(conn,group_id):
    return conn.execute("SELECT DISTINCT person_id,status FROM activity_index WHERE artist_id=? AND kind='group' ORDER BY person_id,status",(group_id,)).fetchall()

def person_candidates(conn,name,birth_date=None):
    """Return candidates only; missing or conflicting dates never trigger merges."""
    grouped={}
    for pid,dob in find_people(conn,name):
        grouped.setdefault(pid,set()).add(dob)
    out=[]
    for pid,dates in sorted(grouped.items()):
        known=sorted(d for d in dates if d)
        status='name_only'
        if birth_date and known:
            status='date_match' if known==[birth_date] else 'date_conflict' if birth_date not in known else 'date_ambiguous'
        out.append({'personId':pid,'birthDates':known,'status':status,'activities':activities(conn,pid)})
    return out

def person_profiles(conn,person_id):
    return [{'ownerId':owner,'legacyId':legacy,'profile':json.loads(payload)} for owner,legacy,payload in conn.execute('SELECT owner_id,legacy_id,payload FROM person_profiles WHERE person_id=? ORDER BY owner_id,legacy_id',(person_id,))]

def group_entity(conn,group_id):
    row=conn.execute('SELECT payload FROM group_entities WHERE group_id=?',(group_id,)).fetchone()
    return json.loads(row[0]) if row else None
