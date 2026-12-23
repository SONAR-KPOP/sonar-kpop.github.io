"""Shared identity directory; IDs are immutable and never inferred from names."""
from .domain_databases import DOMAINS

KINDS={'artist':{'person','group','virtual_person','virtual_group','agency'},
       'project':{'project','season','episode','character'},
       'music':{'song','work','recording','release','contributor'},
       'youtube':{'channel','video'}}

def register(conn,entity_id,domain,kind):
    if domain not in KINDS or kind not in KINDS[domain]:
        raise ValueError('Invalid domain or entity kind')
    if not isinstance(entity_id,str) or not entity_id or entity_id.strip()!=entity_id:
        raise ValueError('Invalid entity ID')
    previous=conn.execute('SELECT domain,kind FROM entity_ids WHERE id=?',(entity_id,)).fetchone()
    if previous is not None:
        if previous!=(domain,kind):
            raise ValueError('Identity collision: '+entity_id)
        return False
    conn.execute('INSERT INTO entity_ids VALUES (?,?,?)',(entity_id,domain,kind))
    return True

def require(conn,entity_id,domain,kind=None):
    row=conn.execute('SELECT domain,kind FROM entity_ids WHERE id=?',(entity_id,)).fetchone()
    if row is None or row[0]!=domain or (kind is not None and row[1]!=kind):
        raise ValueError('Unresolved or incompatible reference: '+entity_id)
    return row
