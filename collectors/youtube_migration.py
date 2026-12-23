"""Offline import of published and review YouTube records, preserving payloads."""
import argparse
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from .domain_databases import YOUTUBE_SCHEMA

def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def migrate(data, destination):
    data=Path(data)
    catalog=json.loads((data/'catalog.json').read_text(encoding='utf-8'))
    channels={c['id']:c for c in catalog['channels']}
    with closing(sqlite3.connect(destination)) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.executescript(YOUTUBE_SCHEMA+"""
        CREATE TABLE IF NOT EXISTS review_videos(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
        """)
        counts={'videos':0,'review':0,'demoSkipped':0,'otherPlatformSkipped':0}
        def insert(table,values):
            old=conn.execute('SELECT * FROM '+table+' WHERE id=?',(values[0],)).fetchone()
            if old is not None and old!=values:
                raise ValueError('Destination conflict: '+table+' '+values[0])
            if old is None:
                conn.execute('INSERT INTO '+table+' VALUES ('+','.join('?' for _ in values)+')',values)
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            for c in channels.values():
                insert('channels',(c['id'],encode(c)))
            for folder,table,key in [('content','videos','videos'),('review-content','review_videos','review')]:
                for path in sorted((data/folder).glob('*.json')):
                    v=json.loads(path.read_text(encoding='utf-8'))
                    if v.get('platform')!='youtube':
                        counts['otherPlatformSkipped']+=1
                        continue
                    if v.get('demo'):
                        counts['demoSkipped']+=1
                        continue
                    if v['id']!='youtube__'+v['platformId'] or path.stem!=v['id']:
                        raise ValueError('Video identity mismatch: '+path.name)
                    if table=='videos':
                        insert(table,(v['id'],v['channelId'],encode(v)))
                        for artist in set(v.get('groupIds',[])+v.get('memberIds',[])):
                            conn.execute('INSERT OR IGNORE INTO video_artists VALUES (?,?)',(v['id'],artist))
                    else:
                        insert(table,(v['id'],encode(v)))
                    counts[key]+=1
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Invalid video references')
        return counts

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    print(migrate(args.data,args.destination))

if __name__=='__main__':main()
