"""Read-only Namuwiki candidate adapter; never promotes dump data."""
import json
from urllib.parse import quote
from .candidate_evidence import stage_candidate
from datetime import datetime,timezone
from .namuwiki import extract_candidates,SourceUnavailable
from .collection_core import put

FIELD_MAP={'legalName':'legalNames','birthDate':'birthDate','soloDebutDate':'debutDate',
           'groupDebutDate':'debutDate','agencyText':'agencyHistory','membershipText':'membershipHistory'}

def adapter(conn,client):
    def collect(entity_id,fields):
        group=conn.execute('SELECT payload FROM group_entities WHERE group_id=?',(entity_id,)).fetchone()
        if group:
            profile=json.loads(group[0]);solo=False
        else:
            rows=conn.execute('SELECT payload FROM person_profiles WHERE person_id=?',(entity_id,)).fetchall()
            if len(rows)!=1:return 'candidate_only'
            profile=json.loads(rows[0][0]);solo=True
        if profile.get('isVirtual'):return 'candidate_only'
        title=profile.get('nameKo') or profile.get('name')
        if not title:return 'candidate_only'
        data=client.article(title)
        if not isinstance(data,dict) or type(data.get('found')) is not bool or data.get('error'):
            raise SourceUnavailable('invalid-response')
        if data['found'] and (not isinstance(data.get('text'),str) or not isinstance(data.get('title'),str)):
            raise SourceUnavailable('invalid-response')
        values=extract_candidates(data['text'],solo) if data['found'] else {}
        candidates={k:v for k,v in values.items() if FIELD_MAP.get(k) in fields}
        now=datetime.now(timezone.utc)
        with conn:
            # A title alone is not identity evidence. Require matching known DOB
            # for person pages; group pages remain staged for manual identity review.
            if solo and data['found'] and profile.get('birthDate') and values.get('birthDate')==profile['birthDate'] and data['title']==title:
                if profile.get('legalNameStatus') not in ('private','not_applicable') and candidates.get('legalName'):
                    stage_candidate(conn,entity_id,'legalNames',candidates['legalName'],'https://namu.wiki/w/'+quote(data['title'],safe=''),now,'namuwiki')
            put(conn,'namuwiki-candidates-v1',entity_id,{'title':data.get('title',title),'found':data['found'],'candidates':candidates,'verificationStatus':'needs_cross_check'},datetime.now(timezone.utc),7 if data['found'] else 1)
        return 'candidate_only'
    return collect
