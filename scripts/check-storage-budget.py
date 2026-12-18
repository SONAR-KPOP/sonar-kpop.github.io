#!/usr/bin/env python3
"""Reject data commits and keep SONAR's Git footprint far below 4 GB."""
import os
import subprocess
import sys

MB = 1_000_000
FILE_LIMIT = 10 * MB
TREE_LIMIT = 200 * MB
HISTORY_WARN = 500 * MB
HISTORY_LIMIT = 2_000 * MB
BLOCKED_DIRS = ("public/data/", "data/", "database/", "raw-data/", "cache/", "exports/", "backups/", "dist/", "node_modules/", "review/", "reports/")
BLOCKED_SUFFIXES = (".sqlite", ".sqlite3", ".db", ".sqlite-wal", ".sqlite-shm", ".db-wal", ".db-shm", ".sqlite3-wal", ".sqlite3-shm", ".bundle", ".zip", ".tar", ".tar.gz", ".tgz", ".pem", ".pfx", ".key", ".mp4", ".webm", ".mov")

def git(*args, input=None):
    return subprocess.run(["git", *args], input=input, check=True, stdout=subprocess.PIPE).stdout

def blocked(path):
    p = path.lower()
    if p == ".env.example":
        return False
    return p.startswith(BLOCKED_DIRS) or p.endswith(BLOCKED_SUFFIXES) or any(
        part == ".env" or part.startswith(".env.") or part in ("node_modules", "__pycache__", ".venv") for part in p.split("/")
    )

def main():
    violations = []
    tree_bytes = 0
    entries = git("ls-tree", "-rlz", "HEAD").split(b"\0")
    for entry in entries:
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        path = os.fsdecode(name)
        if kind != b"blob":
            violations.append(f"Unsupported tracked entry: {path}")
            continue
        size = int(size)
        tree_bytes += size
        if blocked(path):
            violations.append(f"Prohibited data or secret path: {path}")
        if size > FILE_LIMIT:
            violations.append(f"File exceeds 10 MB: {path} ({size:,} bytes)")
    if tree_bytes > TREE_LIMIT:
        violations.append("Current tree exceeds 200 MB")
    objects = git("rev-list", "--objects", "--all", "--no-object-names")
    info = git("cat-file", "--batch-check=%(objecttype) %(objectsize)", input=objects)
    history_bytes = sum(int(size) for kind, size in (line.split() for line in info.splitlines()) if kind == b"blob")
    if history_bytes >= HISTORY_WARN:
        print(f"WARNING: reachable Git blob history is {history_bytes:,} bytes")
    if history_bytes >= HISTORY_LIMIT:
        violations.append("Reachable uncompressed blob history reaches 2 GB safety cutoff")
    print(f"Current tree: {tree_bytes:,} bytes; reachable unique blob history: {history_bytes:,} bytes")
    for item in violations:
        print(f"ERROR: {item}", file=sys.stderr)
    return bool(violations)

if __name__ == "__main__":
    sys.exit(main())
