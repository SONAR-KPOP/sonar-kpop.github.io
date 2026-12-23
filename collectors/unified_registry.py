"""Read unified entities without loading legacy bundle files."""
import json

def get_entity(conn,kind,entity_id):
    tables={'person':'unified_persons','group':'unified_groups'}
    if kind not in tables:
        raise ValueError('Unsupported entity kind')
    cur=conn.execute('SELECT * FROM '+tables[kind]+' WHERE id=?',(entity_id,))
    row=cur.fetchone()
    if row is None:
        raise KeyError(entity_id)
    result=dict(zip((c[0] for c in cur.description),row))
    for key in ('names','nationalities','activities','agencies','profile','verification'):
        if key in result:
            result[key]=json.loads(result[key])
    if kind=='person':
        records={(owner,legacy):json.loads(payload) for owner,legacy,payload in conn.execute(
            'SELECT owner_id,legacy_id,payload FROM person_profiles WHERE person_id=?',(entity_id,))}
        for entry in result['profile'].get('legacy_records',[]):
            entry['profile']=records[(entry['owner_id'],entry['legacy_id'])]
    return result

def edit_entity(conn,kind,entity_id,field,value,source):
    """Atomic compatibility write by unified ID, preserving existing delta chain."""
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        return edit_entity_in_transaction(conn,kind,entity_id,field,value,source)

def edit_entity_in_transaction(conn,kind,entity_id,field,value,source):
    """Reuse registry delta writes inside a caller-owned transaction."""
    if not conn.in_transaction:
        raise ValueError('Active transaction required')
    from .registry_sqlite import delta_base,delta_head,prepare_change,persist_change
    allowed={'birthDate','birthDatePrecision','legalNames','nationalities','birthPlace','gender'}
    get_entity(conn,kind,entity_id)
    if kind=='group':
        targets=[('group',entity_id)]
    elif kind=='person' and field in allowed:
        targets=[]
        for owner,legacy in conn.execute('SELECT owner_id,legacy_id FROM person_profiles WHERE person_id=? ORDER BY owner_id,legacy_id',(entity_id,)):
            if conn.execute('SELECT 1 FROM registry_members WHERE id=? AND group_id=?',(legacy,owner)).fetchone():
                targets.append(('member',legacy))
            elif conn.execute("SELECT 1 FROM registry_bundle_headers WHERE id=? AND json_extract(metadata,'$.artistType')='solo'",(owner,)).fetchone():
                targets.append(('solo',owner))
            else:
                raise ValueError('Unresolved legacy target')
    else:
        raise ValueError('Unsupported unified field')
    if not targets:
        raise ValueError('No writable target')
    base=delta_base(conn)
    seq,previous=delta_head(conn,base)
    changed=0
    for target,tid in sorted(set(targets)):
        prepared=prepare_change(conn,target,tid,field,value,source,'set-field')
        if prepared is not None:
            body,group=prepared
            seq+=1
            event=persist_change(conn,body,group,seq,previous)
            previous=event['hash']
            changed+=1
    return changed
