"""Bounded engine cycle; external providers and publication remain explicit."""
from collections import Counter
from time import monotonic
from .collection_runner import run_batch,ranked_adapter
from .dirty_verification import process
from .collection_bootstrap import bootstrap

def run_cycle(conn,providers,now,limit=100,initialize_schedule=False):
    if type(limit) is not int or not 1<=limit<=10000:raise ValueError('Invalid limit')
    if not providers:raise ValueError('At least one configured provider required')
    started=monotonic()
    initial=bootstrap(conn,now) if initialize_schedule else None
    collection=run_batch(conn,ranked_adapter(conn,providers),now,limit)
    structural=process(conn,limit)
    pending=conn.execute('SELECT COUNT(*) FROM registry_dirty_queue').fetchone()[0]
    evidence=conn.execute('SELECT COUNT(*) FROM verification_evidence').fetchone()[0]
    return {'bootstrap':initial,'collection':dict(Counter(r['result'] for r in collection)),
            'structural':structural,'dirtyRemaining':pending,'evidenceRows':evidence,
            'elapsedSeconds':round(monotonic()-started,3),
            'publicationBlocked':True,'publicationReason':'Full catalog validation and explicit deployment required'}
