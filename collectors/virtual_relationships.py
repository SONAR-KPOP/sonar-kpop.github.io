"""Explicit, sourced virtual-to-real relationships; never identity merges."""
SCHEMA="""
CREATE TABLE IF NOT EXISTS virtual_person_links (
 virtual_id TEXT PRIMARY KEY, real_id TEXT NOT NULL,
 evidence_url TEXT NOT NULL, CHECK(virtual_id<>real_id)
);
CREATE INDEX IF NOT EXISTS virtual_real_lookup ON virtual_person_links(real_id);
"""
from urllib.parse import urlparse

def link(conn,virtual_id,real_id,evidence_url):
    url=urlparse(evidence_url)
    if not virtual_id or not real_id or virtual_id==real_id or url.scheme!='https' or not url.hostname or url.username or url.password:
        raise ValueError('Invalid virtual relationship')
    for pid in (virtual_id,real_id):
        if not conn.execute('SELECT 1 FROM person_profiles WHERE person_id=?',(pid,)).fetchone():
            raise ValueError('Unknown person ID')
    for pid,kind in ((virtual_id,'virtual'),(real_id,'real')):
        kinds={r[0] for r in conn.execute('SELECT kind FROM person_kinds WHERE person_id=?',(pid,))}
        if kinds!={kind}:raise ValueError('Person type mismatch or unknown')
    if conn.execute('SELECT 1 FROM virtual_person_links WHERE real_id=? OR virtual_id=?',(virtual_id,real_id)).fetchone():
        raise ValueError('Virtual relationship chain not allowed')
    existing=conn.execute('SELECT real_id FROM virtual_person_links WHERE virtual_id=?',(virtual_id,)).fetchone()
    if existing and existing[0]!=real_id:raise ValueError('Conflicting virtual relationship')
    conn.execute('INSERT OR IGNORE INTO virtual_person_links VALUES (?,?,?)',(virtual_id,real_id,evidence_url))

def real_person(conn,virtual_id):
    row=conn.execute('SELECT real_id FROM virtual_person_links WHERE virtual_id=?',(virtual_id,)).fetchone()
    return row[0] if row else None

def virtual_people(conn,real_id):
    return [r[0] for r in conn.execute('SELECT virtual_id FROM virtual_person_links WHERE real_id=? ORDER BY virtual_id',(real_id,))]
