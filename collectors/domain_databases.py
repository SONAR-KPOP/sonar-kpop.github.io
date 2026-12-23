"""Independent domain database bootstrap; legacy registry remains untouched."""
import argparse
import sqlite3
from pathlib import Path
from contextlib import closing
from .registry_sqlite import connect
from .projects import SCHEMA as PROJECT_SCHEMA
from .collection_core import SCHEMA as SYSTEM_SCHEMA

MUSIC_SCHEMA = """
CREATE TABLE IF NOT EXISTS songs(id TEXT PRIMARY KEY, title TEXT NOT NULL, profile TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY, title TEXT NOT NULL, profile TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS recordings(id TEXT PRIMARY KEY, song_id TEXT NOT NULL REFERENCES songs(id), profile TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS release_tracks(release_id TEXT REFERENCES releases(id), disc INTEGER NOT NULL, position INTEGER NOT NULL, recording_id TEXT NOT NULL REFERENCES recordings(id), PRIMARY KEY(release_id,disc,position));
CREATE TABLE IF NOT EXISTS credits(recording_id TEXT REFERENCES recordings(id), artist_id TEXT NOT NULL, role TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(recording_id,artist_id,role));
"""
YOUTUBE_SCHEMA = """
CREATE TABLE IF NOT EXISTS channels(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS videos(id TEXT PRIMARY KEY, channel_id TEXT NOT NULL REFERENCES channels(id), payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS channel_artists(channel_id TEXT REFERENCES channels(id), artist_id TEXT NOT NULL, PRIMARY KEY(channel_id,artist_id));
CREATE TABLE IF NOT EXISTS video_artists(video_id TEXT REFERENCES videos(id), artist_id TEXT NOT NULL, PRIMARY KEY(video_id,artist_id));
CREATE TABLE IF NOT EXISTS video_projects(video_id TEXT REFERENCES videos(id), project_id TEXT NOT NULL, PRIMARY KEY(video_id,project_id));
CREATE TABLE IF NOT EXISTS video_music(video_id TEXT REFERENCES videos(id), recording_id TEXT NOT NULL, PRIMARY KEY(video_id,recording_id));
CREATE TABLE IF NOT EXISTS video_metrics(video_id TEXT REFERENCES videos(id), observed_at TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(video_id,observed_at));
CREATE TABLE IF NOT EXISTS channel_metrics(channel_id TEXT REFERENCES channels(id), observed_at TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(channel_id,observed_at));
CREATE TABLE IF NOT EXISTS activity_daily(artist_id TEXT NOT NULL, day TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(artist_id,day));
CREATE TABLE IF NOT EXISTS activity_monthly(artist_id TEXT NOT NULL, month TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(artist_id,month));
"""
ID_SCHEMA = """
CREATE TABLE IF NOT EXISTS entity_ids(id TEXT PRIMARY KEY, domain TEXT NOT NULL, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS domain_candidates(
 id TEXT PRIMARY KEY NOT NULL, entity_id TEXT NOT NULL REFERENCES entity_ids(id),
 field TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
 CHECK(status IN ('pending','accepted','rejected')), decision TEXT);
CREATE INDEX IF NOT EXISTS domain_candidate_pending ON domain_candidates(status,entity_id);
CREATE TABLE IF NOT EXISTS domain_changes(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id TEXT NOT NULL UNIQUE REFERENCES domain_candidates(id),
 domain TEXT NOT NULL, entity_id TEXT NOT NULL REFERENCES entity_ids(id), field TEXT NOT NULL,
 payload TEXT NOT NULL, decision TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued'
 CHECK(status IN ('queued','applied','conflict')));
CREATE TABLE IF NOT EXISTS domain_sync(domain TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0);
"""
SCHEMAS={'project':PROJECT_SCHEMA,'music':MUSIC_SCHEMA,'youtube':YOUTUBE_SCHEMA,'system':SYSTEM_SCHEMA+ID_SCHEMA}
DOMAINS=('artist',*SCHEMAS)

def bootstrap(directory):
    """Create independent files without deleting or migrating legacy records."""
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    paths={domain:directory/(domain+'.sqlite') for domain in DOMAINS}
    with closing(connect(paths['artist'])) as conn:
        if conn.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('Artist integrity check failed')
    for domain,schema in SCHEMAS.items():
        with closing(sqlite3.connect(paths[domain])) as conn:
            conn.execute('PRAGMA foreign_keys=ON')
            conn.executescript(schema)
            if conn.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise ValueError(domain+' integrity check failed')
    return paths

PROJECT_TABLES=('projects','project_groups','project_participants','project_details','project_relations')
SYSTEM_TABLES=('source_outcomes','verification_evidence','collection_cache','collection_schedule','collection_field_state','collection_priority','collection_budget','collection_usage','collection_feedback','lifecycle_watch','lifecycle_events')

def copy_domain(source, destination, tables):
    """Copy one domain atomically; reject conflicting destination records."""
    with closing(sqlite3.connect(destination)) as target:
        target.execute('PRAGMA foreign_keys=ON')
        with target:
            target.execute('BEGIN IMMEDIATE')
            counts={}
            for table in tables:
                columns=[r[1] for r in source.execute('PRAGMA table_info('+table+')')]
                if not columns or columns!=[r[1] for r in target.execute('PRAGMA table_info('+table+')')]:
                    raise ValueError('Schema mismatch: '+table)
                rows=source.execute('SELECT * FROM '+table).fetchall()
                existing=target.execute('SELECT * FROM '+table).fetchall()
                if existing and set(existing)!=set(rows):
                    raise ValueError('Destination conflict: '+table)
                if not existing:
                    target.executemany('INSERT INTO '+table+' VALUES ('+','.join('?' for _ in columns)+')',rows)
                if set(target.execute('SELECT * FROM '+table))!=set(rows):
                    raise ValueError('Copy mismatch: '+table)
                counts[table]=len(rows)
            if target.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Foreign key check failed')
            return counts

def migrate_metadata(legacy, directory):
    """Read a consistent legacy snapshot and copy without deleting the source."""
    legacy=Path(legacy).resolve()
    if not legacy.is_file():
        raise ValueError('Legacy registry does not exist')
    paths=bootstrap(directory)
    if legacy in [p.resolve() for p in paths.values()]:
        raise ValueError('Use a separate destination directory')
    with closing(sqlite3.connect(legacy.as_uri()+'?mode=ro',uri=True)) as source:
        source.execute('BEGIN')
        return {'project':copy_domain(source,paths['project'],PROJECT_TABLES),
                'system':copy_domain(source,paths['system'],SYSTEM_TABLES)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--legacy',type=Path)
    args=parser.parse_args()
    if args.legacy:
        print(migrate_metadata(args.legacy,args.directory))
        return
    for domain,path in bootstrap(args.directory).items():
        print(domain,path)

if __name__=='__main__':main()
