"""Preserve the existing evidence-first music catalog in its own SQLite file."""
import json
from .music_credits import build_catalog

TABLES=('sources','artists','albums','tracks','recordings','works','persons','songs')
def migrate(conn,seed,registry_ids):
    catalog=build_catalog(seed,registry_ids)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('CREATE TABLE IF NOT EXISTS music_catalog_records(kind TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(kind,id))')
        conn.execute('CREATE TABLE IF NOT EXISTS music_catalog_metadata(key TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        counts={}
        for kind in TABLES:
            rows=catalog[kind]
            expected={str(row.get('id',row.get('artistId'))):json.dumps(row,ensure_ascii=False,sort_keys=True) for row in rows}
            if len(expected)!=len(rows) or 'None' in expected:raise ValueError('Invalid music IDs: '+kind)
            old=dict(conn.execute('SELECT id,payload FROM music_catalog_records WHERE kind=?',(kind,)))
            if old and old!=expected:raise ValueError('Music destination conflict: '+kind)
            conn.executemany('INSERT OR IGNORE INTO music_catalog_records VALUES (?,?,?)',[(kind,k,v) for k,v in expected.items()])
            counts[kind]=len(rows)
        for key in ('coverage','review','schemaVersion'):
            value=json.dumps(catalog[key],ensure_ascii=False,sort_keys=True)
            old=conn.execute('SELECT payload FROM music_catalog_metadata WHERE key=?',(key,)).fetchone()
            if old and old[0]!=value:raise ValueError('Music metadata conflict')
            conn.execute('INSERT OR IGNORE INTO music_catalog_metadata VALUES (?,?)',(key,value))
    return counts
