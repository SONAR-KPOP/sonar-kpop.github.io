"""Domain candidate evidence review using existing source reliability and cross checks."""
import json
from urllib.parse import urlsplit
from .cross_evidence import add_evidence,evaluate
from .source_reliability import reliability

def review_candidate(conn,key,now):
    row=conn.execute('SELECT entity_id,field,payload,status FROM domain_candidates WHERE id=?',(key,)).fetchone()
    if row is None or row[3]!='pending':
        raise ValueError('Pending candidate required')
    eid,field,payload,_=row
    result=json.loads(payload)['result']
    scores=[]
    with conn:
        for evidence in result['evidence']:
            if not isinstance(evidence,dict):
                raise ValueError('Structured evidence required')
            kind=evidence['kind']
            if 'value' not in evidence:
                raise ValueError('Source-specific observed value required')
            add_evidence(conn,eid,field,evidence['value'],evidence['url'],now,
                         source_kind=kind,independence_key=evidence.get('independenceKey'))
            scores.append({'url':evidence['url'],**reliability(conn,evidence['url'],field,
                           kind if kind in ('official','press','namuwiki') else 'unknown')})
        report=evaluate(conn,eid,field)
    matches=json.dumps(report['values'],sort_keys=True)==json.dumps([result['value']],sort_keys=True)
    sources=conn.execute('SELECT source_url,source_kind FROM verification_evidence WHERE entity_id=? AND field=?',(eid,field)).fetchall()
    namu=any(kind=='namuwiki' or (urlsplit(url).hostname or '')=='namu.wiki' or (urlsplit(url).hostname or '').endswith('.namu.wiki') for url,kind in sources)
    minimum=2 if namu else 1
    enough=report['independentThresholdCount']>=minimum
    return {'candidateId':key,'evidence':report,'reliability':scores,
            'recommended':report['status']!='conflict' and matches and enough,
            'minimumIndependentSources':minimum,
            'publicationBlocked':True}
