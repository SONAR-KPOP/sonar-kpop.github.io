"""Stage identity-matched scalar evidence; never promote unverified candidates."""
from .cross_evidence import add_evidence,evaluate

def stage_candidate(conn,entity_id,field,value,url,now,kind):
    if field not in {'legalNames','birthDate','debutDate'} or not isinstance(value,str) or not value.strip():
        return None
    state=conn.execute('SELECT status FROM collection_field_state WHERE entity_id=? AND field=?',(entity_id,field)).fetchone()
    if state and state[0] in ('private','not_applicable','verified'):return None
    add_evidence(conn,entity_id,field,value.strip(),url,now,kind)
    return evaluate(conn,entity_id,field)
