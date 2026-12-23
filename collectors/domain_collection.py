"""Validated collection dispatch; adapters produce candidates, never publish directly."""
from .domain_ids import require
from .collection_core import prioritized_due, fields_to_collect, BudgetExceeded

def collect_candidate(system,adapters,entity_id,domain,field):
    identity=require(system,entity_id,domain)
    if domain not in adapters:
        return {'status':'unsupported','id':entity_id,'domain':domain,'field':field}
    result=adapters[domain](entity_id,identity[1],field)
    if not isinstance(result,dict) or result.get('status') not in ('candidate','unknown','failed'):
        raise ValueError('Invalid collection result')
    if result['status']=='candidate' and (not result.get('evidence') or 'value' not in result):
        raise ValueError('Candidate requires value and evidence')
    return {'id':entity_id,'domain':domain,'kind':identity[1],'field':field,
            'result':result,'publicationBlocked':True}

def collect_due(system,adapters,fields_by_domain,now,limit=100):
    """Reuse persistent priority scheduling; candidates await explicit adjudication."""
    results=[]
    for task in prioritized_due(system,now,limit):
        eid=task['entityId']
        row=system.execute('SELECT domain FROM entity_ids WHERE id=?',(eid,)).fetchone()
        if row is None:
            results.append({'id':eid,'status':'unregistered'})
            continue
        domain=row[0]
        fields=fields_to_collect(system,eid,set(fields_by_domain.get(domain,())))
        for field in sorted(fields):
            try:
                candidate=collect_candidate(system,adapters,eid,domain,field)
                if candidate.get('result',{}).get('status')=='candidate':
                    from .domain_candidates import enqueue
                    with system:
                        candidate['candidateId']=enqueue(system,candidate)
                results.append(candidate)
            except BudgetExceeded:
                results.append({'id':eid,'status':'budget_deferred'})
                break
    return results
