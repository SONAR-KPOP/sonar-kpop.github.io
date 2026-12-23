"""Allocate IDs for new registry records after restoring/reviewing the bootstrap ledger."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from .registry import CONFIG, load_bundles
from .migrate_ids import VIRTUAL, VIRTUAL_MEMBERS
from .sonar_ids import RegistryIds, parse_id, _lookup, _next


def replay_extension(ledger, path):
    ids = RegistryIds(ledger)
    with ids._connection() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = list(csv.reader(Path(path).open(encoding="utf8"), delimiter="\t"))
        for ns, key, uid, sid in sorted(rows, key=lambda row: parse_id(row[3])):
            prior = _lookup(db, (ns, key))
            if prior:
                if prior.uid != uid or not db.execute("SELECT 1 FROM sonar_history WHERE sonar_id=? AND uid=?", (sid,uid)).fetchone():
                    raise ValueError("Extension identity mismatch: " + key)
                continue
            if _next(db, parse_id(sid)[0]) != sid:
                raise ValueError("Extension number is occupied: " + sid)
            db.execute("INSERT INTO sonar_entities VALUES (?,?)", (uid,sid))
            db.execute("INSERT INTO sonar_history VALUES (?,?)", (sid,uid))
            db.execute("INSERT INTO sonar_legacy VALUES (?,?,?)", (ns,key,uid))


def register(bundles, ledger):
    ids = RegistryIds(ledger)
    counts = Counter()
    for g in sorted(bundles, key=lambda row: row["id"]):
        for m in sorted(g["members"], key=lambda row: row["id"]):
            if ids.lookup("member", m["id"]):
                continue
            identity = ids.member(m["id"], virtual=m["id"] in VIRTUAL_MEMBERS, gender=m.get("gender", "u"))
            counts[parse_id(identity.sonar_id)[0]] += 1
        if ids.lookup("artist", g["id"]) or g.get("relatedMemberIds"):
            continue
        identity = ids.artist(g, virtual=g["id"] in VIRTUAL)
        counts[parse_id(identity.sonar_id)[0]] += 1
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    if not args.ledger.is_file():
        parser.error("Restore the bootstrap ledger first")
    extension = CONFIG / "sonar-ids-mixed.tsv"
    if extension.exists():
        replay_extension(args.ledger, extension)
    print(json.dumps(register(load_bundles()[0], args.ledger)))
