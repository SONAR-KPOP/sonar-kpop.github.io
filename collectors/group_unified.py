"""Lossless group read projection; membership stays in activity_index."""
import json
SCHEMA = """
CREATE TABLE IF NOT EXISTS unified_groups (
 id TEXT PRIMARY KEY, name TEXT, names TEXT NOT NULL,
 type TEXT, activities TEXT NOT NULL, agencies TEXT NOT NULL,
 profile TEXT NOT NULL, status TEXT, verification TEXT NOT NULL, updated_at TEXT
);
"""
def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def refresh_group(conn,g):
    gid=g['id']
    conn.execute('DELETE FROM unified_groups WHERE id=?',(gid,))
    if g.get('artistType')=='solo':
        return
    names=[]
    for value in [g.get('name'),*(g.get('aliases') or [])]:
        if isinstance(value,str) and value.strip() and value not in names:
            names.append(value)
    profile={k:v for k,v in g.items() if k not in ('members','memberRoster')}
    activities={k:g[k] for k in ('debutDate','debutYear','disbandDate','activityHistory') if k in g}
    conn.execute('INSERT INTO unified_groups VALUES (?,?,?,?,?,?,?,?,?,?)',
        (gid,g.get('name'),encode(names),g.get('gender') or g.get('groupType'),
         encode(activities),encode(g.get('agencyHistory') or []),encode(profile),
         g.get('groupStatus'),encode(g.get('profileSources') or {}),g.get('updatedAt')))
