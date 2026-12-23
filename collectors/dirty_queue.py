"""Transactional, revision-aware pending validation queue."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS registry_dirty_queue (
 kind TEXT NOT NULL, entity_id TEXT NOT NULL, revision INTEGER NOT NULL,
 PRIMARY KEY(kind,entity_id)
);
CREATE INDEX IF NOT EXISTS registry_dirty_revision ON registry_dirty_queue(revision);
"""
def enqueue(conn,kind,entity_id,revision):
    conn.execute("""INSERT INTO registry_dirty_queue VALUES (?,?,?)
      ON CONFLICT(kind,entity_id) DO UPDATE SET revision=max(revision,excluded.revision)""",
      (kind,entity_id,revision))

def dependencies(conn,group_id):
    people={r[0] for r in conn.execute('SELECT person_id FROM activity_index WHERE owner_id=? OR artist_id=?',(group_id,group_id))}
    groups={group_id}
    for pid in people:
        groups.update(r[0] for r in conn.execute("SELECT artist_id FROM activity_index WHERE person_id=? AND kind='group'",(pid,)))
    return {('person',p) for p in people}|{('group',g) for g in groups}

def pending(conn,limit=100):
    return conn.execute('SELECT kind,entity_id,revision FROM registry_dirty_queue ORDER BY revision,kind,entity_id LIMIT ?',(limit,)).fetchall()

def acknowledge(conn,kind,entity_id,revision):
    """Only clear the exact revision that was successfully verified."""
    return conn.execute('DELETE FROM registry_dirty_queue WHERE kind=? AND entity_id=? AND revision=?',(kind,entity_id,revision)).rowcount==1
