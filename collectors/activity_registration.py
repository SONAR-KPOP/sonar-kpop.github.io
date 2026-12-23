"""Append approved group activity to an existing member, preserving history."""
from datetime import date
from .registry_sqlite import get_group,prepare_change,delta_base,delta_head,persist_change,validate_change
from .virtual_policy import is_virtual

def register_membership(conn,person_id,group_id,status,stage_name,start,end,source,approval):
    if status not in ('current','former','unknown') or not isinstance(stage_name,str) or not stage_name.strip() or not isinstance(approval,str) or not approval.strip():
        raise ValueError('Explicit activity and approval required')
    for value in (start,end):
        if value is not None and date.fromisoformat(value).isoformat()!=value:raise ValueError('Invalid date')
    if start and end and start>end:raise ValueError('Invalid period')
    if status=='current' and end:raise ValueError('Current activity cannot have an end date')
    validate_change('member','membershipHistory',source)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        owner=conn.execute('SELECT group_id FROM registry_members WHERE id=?',(person_id,)).fetchone()
        if not owner:raise KeyError(person_id)
        group=get_group(conn,owner[0]);target=get_group(conn,group_id)
        record=next(m for m in group['members'] if m['id']==person_id)
        if target.get('artistType')=='solo' or is_virtual(group,record) or is_virtual(target):
            raise ValueError('Only real group membership supported')
        history=list(record.get('membershipHistory') or [])
        entry={'groupId':group_id,'status':status,'stageName':stage_name,'startDate':start,'endDate':end,'evidenceUrl':source['sourceUrl'],'approvalReference':approval}
        if entry in history:return False
        if any(h.get('groupId')==group_id and h.get('startDate')==start for h in history):
            raise ValueError('Existing period requires explicit reconciliation')
        base=delta_base(conn)
        body,updated=prepare_change(conn,'member',person_id,'membershipHistory',history+[entry],source,'set-field')
        seq,previous=delta_head(conn,base)
        persist_change(conn,body,updated,seq+1,previous)
        return True

def close_membership(conn,person_id,group_id,start,end,source,approval):
    if not approval or not end or date.fromisoformat(end).isoformat()!=end or (start and start>end):
        raise ValueError('Valid end date and approval required')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        owner=conn.execute('SELECT group_id FROM registry_members WHERE id=?',(person_id,)).fetchone()
        if not owner:raise KeyError(person_id)
        group=get_group(conn,owner[0])
        record=next(m for m in group['members'] if m['id']==person_id)
        if is_virtual(group,record):raise ValueError('Virtual activity excluded')
        history=list(record.get('membershipHistory') or [])
        matches=[i for i,h in enumerate(history) if h.get('groupId')==group_id and h.get('startDate')==start]
        if len(matches)!=1:raise ValueError('Exact activity period required')
        i=matches[0];old=history[i]
        if old.get('status')=='former' and old.get('endDate')==end:return False
        if old.get('status')!='current' or old.get('endDate'):raise ValueError('Existing period conflict')
        history[i]={**old,'status':'former','endDate':end,'endEvidenceUrl':source['sourceUrl'],'endApprovalReference':approval}
        base=delta_base(conn)
        body,updated=prepare_change(conn,'member',person_id,'membershipHistory',history,source,'set-field')
        seq,previous=delta_head(conn,base)
        persist_change(conn,body,updated,seq+1,previous)
        return True

def link_solo(conn,person_id,solo_id,source,approval):
    if not isinstance(approval,str) or not approval.strip():raise ValueError('Approval required')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        owner=conn.execute('SELECT group_id FROM registry_members WHERE id=?',(person_id,)).fetchone()
        if not owner:raise KeyError(person_id)
        group=get_group(conn,owner[0]);solo=get_group(conn,solo_id)
        record=next(m for m in group['members'] if m['id']==person_id)
        if solo.get('artistType')!='solo' or is_virtual(group,record) or is_virtual(solo):raise ValueError('Real solo profile required')
        if solo.get('reviewedMemberId')==person_id:return False
        if solo.get('reviewedMemberId') or (solo.get('relatedMemberIds') and set(solo['relatedMemberIds'])!={person_id}):raise ValueError('Existing identity link conflict')
        a=record.get('birthDate');b=solo.get('personProfile',{}).get('birthDate')
        if a and b and not (a.startswith(b) or b.startswith(a)):raise ValueError('Birth date conflict')
        base=delta_base(conn)
        body,updated=prepare_change(conn,'solo-link',solo_id,'reviewedMemberId',person_id,{**source,'approvalReference':approval},'set-field')
        seq,previous=delta_head(conn,base)
        persist_change(conn,body,updated,seq+1,previous)
        return True
