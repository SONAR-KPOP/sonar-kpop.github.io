"""Lossless bundle reconstruction from normalized SQL records.

Keep roster and unknown metadata intact; preserve original member ordering.
"""
import json

def reconstruct_bundle(conn,gid):
    """Compatibility reader using canonical SQLite storage, not legacy payload."""
    return reconstruct_split(conn,gid)

def verify_roundtrip(conn):
    from .registry_sqlite import fingerprint
    count=0
    for gid,payload in conn.execute('SELECT id,payload FROM registry_groups ORDER BY id'):
        if payload!='{}' and fingerprint(reconstruct_split(conn,gid))!=fingerprint(json.loads(payload)):
            raise ValueError('Bundle roundtrip mismatch: '+gid)
        reconstruct_split(conn,gid)
        count+=1
    return count

SCHEMA="""CREATE TABLE IF NOT EXISTS registry_bundle_headers (
    id TEXT PRIMARY KEY REFERENCES registry_groups(id),
    metadata TEXT NOT NULL, member_order TEXT NOT NULL
);"""

def refresh_header(conn,bundle):
    from .registry_sqlite import canonical
    metadata={k:v for k,v in bundle.items() if k!='members'}
    order=[m['id'] for m in bundle['members']]
    conn.execute('INSERT OR REPLACE INTO registry_bundle_headers VALUES (?,?,?)',
                 (bundle['id'],canonical(metadata),canonical(order)))

def ensure_headers(conn):
    conn.execute(SCHEMA)
    for (payload,) in conn.execute('SELECT payload FROM registry_groups WHERE id NOT IN (SELECT id FROM registry_bundle_headers)'):
        refresh_header(conn,json.loads(payload))

def reconstruct_split(conn,gid):
    row=conn.execute('SELECT metadata,member_order FROM registry_bundle_headers WHERE id=?',(gid,)).fetchone()
    if row is None:
        raise KeyError(gid)
    bundle,order=map(json.loads,row)
    members={mid:json.loads(payload) for mid,payload in conn.execute(
        'SELECT id,payload FROM registry_members WHERE group_id=?',(gid,))}
    if len(order)!=len(members) or set(order)!=set(members):
        raise ValueError('Member coverage mismatch: '+gid)
    bundle['members']=[members[mid] for mid in order]
    return bundle

def compact_legacy(conn):
    """Discard redundant full bundles only after lossless verification."""
    from .registry_sqlite import fingerprint
    for gid,payload in conn.execute("SELECT id,payload FROM registry_groups WHERE payload!='{}'").fetchall():
        if fingerprint(reconstruct_split(conn,gid))!=fingerprint(json.loads(payload)):
            raise ValueError('Cannot compact inconsistent bundle: '+gid)
        conn.execute("UPDATE registry_groups SET payload='{}' WHERE id=?",(gid,))
