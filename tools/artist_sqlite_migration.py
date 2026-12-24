"""Lossless ARTIST catalog migration; no deployment or source deletion."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def records(source):
    source = Path(source)
    if source.is_dir():
        items = [(p.name, p.read_bytes()) for p in sorted((source / "config" / "groups").glob("*.json"))]
    else:
        with ZipFile(source) as z:
            items = [(PurePosixPath(n).name, z.read(n)) for n in z.namelist()
                     if PurePosixPath(n).parts[-3:-1] == ("config", "groups") and n.endswith(".json")]
    result = {}
    for name, raw in items:
        obj = json.loads(raw.decode("utf-8-sig"))
        key = Path(name).stem
        if not isinstance(obj, dict) or obj.get("id") != key or key in result:
            raise ValueError(f"Invalid or duplicate artist: {name}")
        result[key] = obj
    if not result:
        raise ValueError("No artist records found")
    return result

def load_artists(path):
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT payload FROM artist ORDER BY id")]

def migrate(source, destination):
    expected = records(source)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(destination) as db:
            db.execute("CREATE TABLE artist (id TEXT PRIMARY KEY, name TEXT, gender TEXT, artist_type TEXT, payload TEXT NOT NULL CHECK(json_valid(payload)), hash TEXT NOT NULL)")
            db.execute("CREATE INDEX artist_name ON artist(name)")
            db.execute("CREATE INDEX artist_type_gender ON artist(artist_type, gender)")
            for key, obj in sorted(expected.items()):
                payload = canonical(obj)
                db.execute("INSERT INTO artist VALUES (?,?,?,?,?,?)", (key, obj.get("name"), obj.get("gender"), obj.get("artistType"), payload, hashlib.sha256(payload.encode()).hexdigest()))
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite integrity check failed")
        actual = {obj["id"]: obj for obj in load_artists(destination)}
        if actual != expected:
            raise ValueError("Round-trip comparison failed")
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return len(expected)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Recovery ZIP or extracted repository root")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(f"Verified {migrate(args.source, args.destination)} artist records")
