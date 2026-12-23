"""Persistent candidate inbox; adjudication never writes canonical domain data."""
import hashlib
import json
from .domain_ids import require

def enqueue(conn, candidate):
    identity=require(conn,candidate['id'],candidate['domain'])
    result=candidate['result']
    if result.get('status')!='candidate' or 'value' not in result or not result.get('evidence'):
        raise ValueError('Only evidenced candidates can be queued')
    payload=json.dumps(candidate,sort_keys=True,ensure_ascii=False,allow_nan=False)
    key=hashlib.sha256(payload.encode()).hexdigest()
    conn.execute('INSERT OR IGNORE INTO domain_candidates(id,entity_id,field,payload) VALUES (?,?,?,?)',
                 (key,candidate['id'],candidate['field'],payload))
    return key

def adjudicate(conn,key,accepted,reviewer,reason):
    if type(accepted) is not bool or not reviewer.strip() or not reason.strip():
        raise ValueError('Explicit review decision required')
    decision=json.dumps({'reviewer':reviewer,'reason':reason},ensure_ascii=False)
    changed=conn.execute("UPDATE domain_candidates SET status=?,decision=? WHERE id=? AND status='pending'",
                         ('accepted' if accepted else 'rejected',decision,key)).rowcount
    if changed!=1:
        raise ValueError('Candidate missing or already adjudicated')
