"""Conservative, repeatable bootstrap from indexed registry profiles."""
import json
from collections import defaultdict,Counter
from .collection_core import INTERVALS,STABLE_FIELDS,DYNAMIC_FIELDS,schedule,stamp

TRUSTED={'cross_checked','owner_confirmed','verified','official_confirmed'}

def field_status(profile,field,now):
    if profile.get('isVirtual') and field in {'legalNames','birthDate'}:return 'not_applicable'
    if field=='legalNames' and profile.get('legalNameStatus') in {'private','not_applicable'}:return profile['legalNameStatus']
    value=profile.get(field)
    if not value:return 'unconfirmed'
    if field in {'birthDate','debutDate'}:
        from datetime import date
        try:
            parsed=date.fromisoformat(value)
            if parsed>now.date():return 'unconfirmed'
        except (ValueError,TypeError):return 'unconfirmed'
    evidence=(profile.get('fieldEvidence') or {}).get(field,[])
    if not isinstance(evidence,list):evidence=[]
    source=(profile.get('profileSources') or {}).get(field)
    if isinstance(source,dict):
        # profileSources is attached to the current field by prepare_change.
        # Explicit mismatching values still invalidate the evidence.
        evidence=[*evidence,{'value':value,**source}]
    return 'verified' if any(isinstance(e,dict) and e.get('verificationStatus') in TRUSTED and e.get('value')==value and e.get('sourceUrl') for e in evidence) else 'unconfirmed'

def bootstrap(conn,now):
    """Explicit migration; preserve all existing schedule and field decisions."""
    entities=defaultdict(list)
    for pid,payload in conn.execute('SELECT person_id,payload FROM person_profiles'):
        entities[pid].append(('person',json.loads(payload)))
    for gid,payload in conn.execute('SELECT group_id,payload FROM group_entities'):
        entities[gid].append(('group',json.loads(payload)))
    for pid,status in conn.execute('SELECT project_id,status FROM projects'):
        entities[pid].append(('project',{'activityStatus':'project_ended' if status=='ended' else status}))
    counts=Counter()
    with conn:
        for eid,records in sorted(entities.items()):
            states={r.get('groupStatus' if k=='group' else 'activityStatus','unknown') for k,r in records}
            state=next(iter(states)) if len(states)==1 else 'unknown'
            if state not in INTERVALS:state='unknown'
            if not conn.execute('SELECT 1 FROM collection_schedule WHERE entity_id=?',(eid,)).fetchone():
                schedule(conn,eid,state,now)
                counts['schedulesAdded']+=1
            fields=STABLE_FIELDS|DYNAMIC_FIELDS if records[0][0]=='person' else {'debutDate','agencyHistory','activityStatus','membershipHistory'}
            for field in sorted(fields):
                statuses={field_status(r,field,now) for _,r in records}
                values={json.dumps(r.get(field),sort_keys=True,ensure_ascii=False) for _,r in records if r.get(field)}
                status='private' if 'private' in statuses else 'not_applicable' if statuses=={'not_applicable'} else 'verified' if statuses=={'verified'} and len(values)==1 else 'unconfirmed'
                cur=conn.execute('INSERT OR IGNORE INTO collection_field_state VALUES (?,?,?,?)',(eid,field,status,stamp(now)))
                if cur.rowcount:counts[status]+=1
    return {'entities':len(entities),**counts}
