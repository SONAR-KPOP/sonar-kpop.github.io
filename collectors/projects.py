"""Project participation, independent of group membership and person identity."""
SCHEMA="""
CREATE TABLE IF NOT EXISTS projects (
 project_id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
 status TEXT NOT NULL, expected_participants INTEGER
);
CREATE TABLE IF NOT EXISTS project_groups (
 project_id TEXT NOT NULL REFERENCES projects(project_id), group_id TEXT NOT NULL,
 relation TEXT NOT NULL, PRIMARY KEY(project_id,group_id,relation)
);
CREATE TABLE IF NOT EXISTS project_participants (
 project_id TEXT NOT NULL REFERENCES projects(project_id), person_id TEXT NOT NULL,
 outcome TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(project_id,person_id)
);
CREATE TABLE IF NOT EXISTS project_details (
 project_id TEXT PRIMARY KEY REFERENCES projects(project_id),
 names TEXT NOT NULL DEFAULT '[]', period TEXT NOT NULL DEFAULT '{}',
 organizations TEXT NOT NULL DEFAULT '[]', profile TEXT NOT NULL DEFAULT '{}',
 verification TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS project_relations (
 project_id TEXT NOT NULL REFERENCES projects(project_id),
 target_id TEXT NOT NULL REFERENCES projects(project_id),
 relation TEXT NOT NULL, PRIMARY KEY(project_id,target_id,relation),
 CHECK(project_id<>target_id)
);
CREATE INDEX IF NOT EXISTS project_person_lookup ON project_participants(person_id);
"""
def seed_projects(conn):
    conn.execute("INSERT OR IGNORE INTO projects VALUES (?,?,?,?,?)",
                 ('project-girls-reverse','소녀 리버스','audition','ended',30))
    conn.execute("INSERT OR IGNORE INTO project_groups VALUES (?,?,?)",
                 ('project-girls-reverse','feverse','formed_group'))

def register_participant(conn,project_id,person_id,outcome,evidence):
    if outcome not in ('debuted','not_debuted','unknown') or not evidence.strip():
        raise ValueError('Invalid participation evidence or outcome')
    if not conn.execute('SELECT 1 FROM person_profiles WHERE person_id=?',(person_id,)).fetchone():
        raise ValueError('Unknown person ID')
    conn.execute('INSERT INTO project_participants VALUES (?,?,?,?) ON CONFLICT(project_id,person_id) DO UPDATE SET outcome=excluded.outcome,evidence=excluded.evidence',
                 (project_id,person_id,outcome,evidence))
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='unified_persons'").fetchone():
        from .person_unified import refresh_person
        refresh_person(conn,person_id)

def participants(conn,project_id):
    return conn.execute('SELECT person_id,outcome,evidence FROM project_participants WHERE project_id=? ORDER BY person_id',(project_id,)).fetchall()
