"""Group-page secondary evidence adapter; no automatic identity merges."""
import json
from .candidate_evidence import stage_candidate
from datetime import datetime,timezone
from .legal_name_secondary_audit import profiles,slug,norm,load_page
from .collection_core import get,put,source_key

def collect_group(conn,cache,group_id,now,provider=None,loader=load_page):
    row=conn.execute('SELECT payload FROM group_entities WHERE group_id=?',(group_id,)).fetchone()
    if not row:return []
    group=json.loads(row[0])
    labels=[group.get('name'),group.get('nameEn'),group.get('nameKo'),*group.get('aliases',[])]
    slugs=list(dict.fromkeys(slug(x) for x in labels if x))
    for key in [x for x in slugs if x][:2]:
        url='https://karchives.com/'+key+'/'
        page=cache.fetch('karchives-html-v1',url,loader,provider=provider)
        parsed_key=source_key(page['url'])
        hit=get(conn,'karchives-parsed-v1',parsed_key,now)
        observations=hit[0] if hit else profiles(page['html'],labels)
        if observations is None:continue
        with conn:
            put(conn,'karchives-parsed-v1',parsed_key,observations,now,7)
        output=[]
        for pid,payload in conn.execute("SELECT DISTINCT p.person_id,p.payload FROM person_profiles p JOIN activity_index a ON a.person_id=p.person_id WHERE a.artist_id=? AND a.kind='group'",(group_id,)):
            person=json.loads(payload)
            if person.get('isVirtual') or person.get('legalNameStatus') in ('private','not_applicable'):continue
            state=conn.execute("SELECT status FROM collection_field_state WHERE entity_id=? AND field='legalNames'",(pid,)).fetchone()
            if state and state[0] in ('verified','private','not_applicable'):continue
            names={norm(n) for n in [person.get('name'),*person.get('aliases',[])] if isinstance(n,str) and n}
            matches=[o for o in observations if person.get('birthDate')==o['birthDate'] and names & {norm(o.get('stage')),norm(o.get('heading'))}]
            if len(matches)==1:
                output.append({'entityId':pid,'sourceUrl':page['url'],'candidate':matches[0],'verificationStatus':'needs_cross_check'})
        with conn:
            for item in output:
                stage_candidate(conn,item['entityId'],'legalNames',item['candidate']['name'],item['sourceUrl'],now,'secondary')
                put(conn,'karchives-candidates-v1',item['entityId']+'|'+group_id,item,now,7)
        return output
    return []
