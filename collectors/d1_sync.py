"""Prepare bounded, idempotent D1 delta batches without touching production."""
from .registry_sqlite import delta_since, fingerprint, canonical

def prepare_batch(conn,remote_revision,remote_digest,remote_baseline,limit=100):
    if not 1<=limit<=100:raise ValueError('Invalid batch size')
    doc=delta_since(conn,remote_revision,limit+1)
    if doc['baseline']!=remote_baseline or doc['anchor']!=remote_digest:
        raise ValueError('Remote history diverged')
    events=doc['events'][:limit]
    previous=remote_digest
    statements=[]
    for seq,event in enumerate(events,remote_revision+1):
        raw={k:v for k,v in event.items() if k!='hash'}
        if raw['seq']!=seq or raw['previous']!=previous or fingerprint(raw)!=event['hash']:
            raise ValueError('Invalid delta chain')
        statements.append({'sql':'INSERT INTO sonar_registry_changes(revision,digest,payload) VALUES (?,?,?) ON CONFLICT(revision) DO NOTHING','params':[seq,event['hash'],canonical(raw)]})
        previous=event['hash']
    return {'baseline':remote_baseline,'after':remote_revision,'anchor':remote_digest,
            'revision':remote_revision+len(events),'digest':previous,'statements':statements,
            'events':events,'hasMore':len(doc['events'])>limit}

def verify_remote_batch(batch,rows):
    expected=[(e['seq'],e['hash']) for e in batch['events']]
    actual=[(r['revision'],r['digest']) for r in rows]
    if actual!=expected:raise ValueError('Remote batch verification failed')
    return batch['revision'],batch['digest']
