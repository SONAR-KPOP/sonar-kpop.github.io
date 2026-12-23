"""Explicitly approved missing-field registration using the existing delta transaction."""
from datetime import date
from .registry_sqlite import get_group,prepare_change,delta_base,delta_head,persist_change
from .collection_core import set_field_state
from .cross_evidence import evaluate
from .virtual_policy import is_virtual

def register_field(conn,kind,entity_id,field,value,now,approval,language=None):
    if (kind,field) not in {('member','birthDate'),('group','debutDate'),('member','legalNames')}:
        raise ValueError('Unsupported registration target')
    if field=='legalNames':
        import re
        if not isinstance(value,str) or not value.strip() or value!=value.strip() or not isinstance(language,str) or not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*',language):
            raise ValueError('Explicit name and language required')
        if value.casefold() in {'unknown','private','n/a','미확인','비공개','불명'}:
            raise ValueError('Placeholder is not a legal name')
    elif not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value or date.fromisoformat(value)>now.date():
        raise ValueError('Invalid date')
    if not isinstance(approval,str) or not approval.strip():raise ValueError('Explicit approval required')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        state=conn.execute('SELECT status FROM collection_field_state WHERE entity_id=? AND field=?',(entity_id,field)).fetchone()
        if state and state[0] in ('private','not_applicable','verified'):return False
        if kind=='member':
            row=conn.execute('SELECT group_id FROM registry_members WHERE id=?',(entity_id,)).fetchone()
            if not row:raise KeyError(entity_id)
            group=get_group(conn,row[0])
            record=next(m for m in group['members'] if m['id']==entity_id)
        else:
            group=get_group(conn,entity_id);record=group
            if group.get('artistType')=='solo':raise ValueError('Solo activity requires separate approval')
        if is_virtual(group,record) or record.get(field):return False
        if field=='legalNames' and (record.get('legalNameStatus') in ('private','not_applicable','confirmed') or record.get('legalNameHistory') or record.get('legalName') or record.get('birthName')):return False
        evidence=evaluate(conn,entity_id,field)
        if evidence['status']!='corroborated_candidate' or evidence['values']!=[value]:
            raise ValueError('Matching corroborated evidence required')
        source={'sourceUrl':evidence['sources'][0],'sourceUrls':evidence['sources'],
                'sourceType':'owner-approved-cross-evidence','checkedAt':now.date().isoformat(),
                'verificationStatus':'owner_confirmed','approvalReference':approval}
        base=delta_base(conn)
        prepared=prepare_change(conn,kind,entity_id,field,{language:value} if field=='legalNames' else value,source,'set-field')
        if prepared is None:return False
        body,updated=prepared
        seq,previous=delta_head(conn,base)
        persist_change(conn,body,updated,seq+1,previous)
        set_field_state(conn,entity_id,field,'verified',now)
        return True


def register_date(conn,kind,entity_id,field,value,now,approval):
    if field not in ('birthDate','debutDate'):raise ValueError('Date field required')
    return register_field(conn,kind,entity_id,field,value,now,approval)

def register_legal_name(conn,entity_id,value,language,now,approval):
    return register_field(conn,'member',entity_id,'legalNames',value,now,approval,language)
