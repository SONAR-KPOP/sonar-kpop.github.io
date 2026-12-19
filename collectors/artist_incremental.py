"""Deterministic artist change plans; no implicit deletion or identity rewriting."""
import hashlib
import json

def fingerprint(record):
    payload = json.dumps(record, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def index(records):
    result = {}
    for record in records:
        key = record["id"]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("Invalid or duplicate artist ID")
        result[key] = fingerprint(record)
    return result

def plan(previous, records):
    """Previous is the last successfully persisted fingerprint manifest."""
    current = index(records)
    return {
        "added": sorted(current.keys() - previous.keys()),
        "changed": sorted(k for k in current.keys() & previous.keys()
                          if current[k] != previous[k]),
        "unchanged": sorted(k for k in current.keys() & previous.keys()
                            if current[k] == previous[k]),
        "missing_review": sorted(previous.keys() - current.keys()),
        "manifest": current,
    }
