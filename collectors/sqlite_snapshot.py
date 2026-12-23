"""Consistent SQLite snapshots for transfer to an external durable store."""
import argparse
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def snapshot(source,target,expected=None):
    source,target=Path(source),Path(target)
    if not source.is_file() or source.resolve()==target.resolve():
        raise ValueError('Invalid snapshot paths')
    if expected is not None and digest(source)!=expected:
        raise ValueError('Snapshot checksum mismatch')
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=target.parent,prefix='.sqlite-')
    os.close(fd)
    try:
        src=sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            dst=sqlite3.connect(tmp)
            try:
                src.backup(dst)
                if dst.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                    raise ValueError('SQLite integrity check failed')
            finally:dst.close()
        finally:src.close()
        # Never replace a live database or an existing backup.
        os.link(tmp,target)
        return digest(target)
    finally:Path(tmp).unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('target',type=Path)
    p.add_argument('--expected-sha256')
    a=p.parse_args()
    print(snapshot(a.source,a.target,a.expected_sha256))

if __name__=='__main__':main()
