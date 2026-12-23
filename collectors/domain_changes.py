"""Durable outbox for approved domain changes; no implicit canonical writes."""
import json
from .domain_ids import require
from .domain_writers import ChangeConflict

def queue_approved(conn,key):
    row=conn.execute('SELECT entity_id,field,payload,decision,status FROM domain_candidates WHERE id=?',(key,)).fetchone()
    if row is None or row[4]!='accepted' or not row[3]:
        raise ValueError('Explicitly accepted candidate required')
    eid,field,payload,decision,_=row
    data=json.loads(payload)
    domain=data['domain']
    require(conn,eid,domain)
    conn.execute('INSERT OR IGNORE INTO domain_changes(candidate_id,domain,entity_id,field,payload,decision) VALUES (?,?,?,?,?,?)',
                 (key,domain,eid,field,payload,decision))
    return conn.execute('SELECT seq FROM domain_changes WHERE candidate_id=?',(key,)).fetchone()[0]

def pending(conn,domain,limit=100):
    if type(limit) is not int or not 1<=limit<=10000:
        raise ValueError('Invalid limit')
    return [{'seq':r[0],'candidateId':r[1],'payload':json.loads(r[2]),'decision':json.loads(r[3])}
            for r in conn.execute("SELECT seq,candidate_id,payload,decision FROM domain_changes WHERE domain=? AND status='queued' ORDER BY seq LIMIT ?",(domain,limit))]

def apply_pending(system,target,domain,writer,limit=100):
    """Writer must compare expected old value and write using target transaction.
    Target receipt commits with the write, allowing safe replay after interruption.
    Run with dedicated connections and one worker per domain.
    """
    if domain not in ('artist','project','music','youtube'):
        raise ValueError('Invalid target domain')
    if system.in_transaction or target.in_transaction:
        raise ValueError('Dedicated idle connections required')
    target.execute('CREATE TABLE IF NOT EXISTS domain_applied_changes(candidate_id TEXT PRIMARY KEY NOT NULL, payload TEXT NOT NULL)')
    results=[]
    for change in pending(system,domain,limit):
        key=change['candidateId']
        payload=json.dumps(change['payload'],sort_keys=True,ensure_ascii=False)
        try:
            with target:
                target.execute('BEGIN IMMEDIATE')
                receipt=target.execute('SELECT payload FROM domain_applied_changes WHERE candidate_id=?',(key,)).fetchone()
                if receipt is not None:
                    if receipt[0]!=payload:raise ValueError('Receipt mismatch')
                else:
                    writer(target,change)
                    target.execute('INSERT INTO domain_applied_changes VALUES (?,?)',(key,payload))
        except ChangeConflict as exc:
            with system:
                system.execute('CREATE TABLE IF NOT EXISTS domain_change_conflicts(candidate_id TEXT PRIMARY KEY, reason TEXT NOT NULL)')
                system.execute('INSERT OR REPLACE INTO domain_change_conflicts VALUES (?,?)',(key,str(exc)))
                system.execute("UPDATE domain_changes SET status='conflict' WHERE candidate_id=? AND status='queued'",(key,))
            continue
        with system:
            changed=system.execute("UPDATE domain_changes SET status='applied' WHERE candidate_id=? AND status='queued'",(key,)).rowcount
            if changed:
                system.execute('INSERT INTO domain_sync(domain,revision) VALUES (?,1) ON CONFLICT(domain) DO UPDATE SET revision=revision+1',(domain,))
        results.append(key)
    return results

def propose_reversal(target,key):
    """Return a compensating proposal, never overwrite a later edit.
    Caller must attach fresh evidence and obtain explicit approval.
    """
    row=target.execute('SELECT entity_id,field,before_value,after_value FROM domain_field_history WHERE candidate_id=?',(key,)).fetchone()
    receipt=target.execute('SELECT payload FROM domain_applied_changes WHERE candidate_id=?',(key,)).fetchone()
    if row is None or receipt is None:raise ValueError('Applied change history required')
    original=json.loads(receipt[0])
    if (row[0],row[1])!=(original['id'],original['field']):raise ValueError('History mismatch')
    return {'id':row[0],'domain':original['domain'],'kind':original['kind'],'field':row[1],
            'expectedValue':json.loads(row[3]),'value':json.loads(row[2]),'reverses':key,
            'publicationBlocked':True}
