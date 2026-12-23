"""Bounded collection orchestration with an injected provider adapter."""
from .collection_core import (prioritized_due,fields_to_collect,record_collection_result,
    acknowledge_priority,BudgetExceeded,STABLE_FIELDS,DYNAMIC_FIELDS,stamp)

def run_batch(conn,adapter,now,limit=100):
    """Adapter receives entity ID and fields; returns changed/unchanged/failed.
    Provider must persist validated changes before reporting success.
    Quota exhaustion defers work without counting it as a failure.
    """
    results=[]
    for task in prioritized_due(conn,now,limit):
        eid=task['entityId']
        fields=fields_to_collect(conn,eid,STABLE_FIELDS|DYNAMIC_FIELDS)
        if not fields:
            results.append({'entityId':eid,'result':'skipped'})
            continue
        try:
            result=adapter(eid,fields)
        except BudgetExceeded:
            results.append({'entityId':eid,'result':'budget_deferred'})
            continue
        except Exception:
            result='failed'
        if result=='candidate_only':
            results.append({'entityId':eid,'result':result})
            continue
        if result not in ('changed','unchanged','failed'):
            raise ValueError('Invalid adapter result')
        feedback=record_collection_result(conn,eid,result,now)
        # Clear the consumed priority even on failure, so retry backoff is respected.
        if task['requestedAt'] is not None:
            with conn:acknowledge_priority(conn,eid,task['requestedAt'])
        results.append({'entityId':eid,'result':result,'feedback':feedback})
    return results

def ranked_adapter(conn,providers):
    """Rank providers by mean reliability over requested supported fields.
    Invoke each provider at most once per entity; do not promote candidates.
    """
    from .source_reliability import reliability
    def collect(entity_id,fields):
        ranked=[]
        for p in providers:
            supported=set(fields)&set(p['fields'])
            if supported:
                score=sum(reliability(conn,p['id'],f,p['kind'])['score'] for f in supported)/len(supported)
                ranked.append((score,p['id'],p,supported))
        candidate=False
        for _,_,provider,supported in sorted(ranked,key=lambda x:(-x[0],x[1])):
            result=provider['collect'](entity_id,supported)
            if result not in ('candidate_only','failed','unchanged','changed'):
                raise ValueError('Invalid provider result')
            candidate=candidate or result!='failed'
        return 'candidate_only' if candidate else 'failed'
    return collect
