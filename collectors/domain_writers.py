"""Conservative canonical writers for existing scalar fields; no identity or relation edits."""
import json

FIELDS={
 ('project','project','name'):('projects','project_id','name'),
 ('music','song','title'):('songs','id','title'),
 ('music','release','title'):('releases','id','title'),
}
class ChangeConflict(ValueError):
    pass

def write_scalar(conn,change):
    data=change['payload']
    result=data['result']
    spec=FIELDS.get((data['domain'],data['kind'],data['field']))
    if spec is None:raise ValueError('Unsupported canonical field')
    if 'expectedValue' not in result:raise ValueError('Expected previous value required')
    value=result['value']
    if not isinstance(value,str) or not value.strip():raise ValueError('Nonempty text required')
    table,key,column=spec
    row=conn.execute(f'SELECT {column} FROM {table} WHERE {key}=?',(data['id'],)).fetchone()
    if row is None or row[0]!=result['expectedValue']:raise ChangeConflict('Missing target or stale previous value')
    conn.execute(f'UPDATE {table} SET {column}=? WHERE {key}=?',(value,data['id']))
    conn.execute('CREATE TABLE IF NOT EXISTS domain_field_history(candidate_id TEXT PRIMARY KEY NOT NULL, entity_id TEXT NOT NULL, field TEXT NOT NULL, before_value TEXT NOT NULL, after_value TEXT NOT NULL, evidence TEXT NOT NULL, decision TEXT NOT NULL)')
    encode=lambda v:json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False)
    conn.execute('INSERT INTO domain_field_history VALUES (?,?,?,?,?,?,?)',
        (change['candidateId'],data['id'],data['field'],encode(row[0]),encode(value),encode(result['evidence']),encode(change['decision'])))

JSON_FIELDS={
 ('youtube','video','title'):('videos','payload'),
 ('youtube','video','description'):('videos','payload'),
}
def write_canonical(conn,change):
    data=change['payload']
    key=(data['domain'],data['kind'],data['field'])
    if key[0]=='artist':return write_artist(conn,change)
    if key in FIELDS:return write_scalar(conn,change)
    if key not in JSON_FIELDS:raise ValueError('Unsupported canonical field')
    table,column=JSON_FIELDS[key]
    result=data['result']
    if 'expectedValue' not in result or not isinstance(result['value'],str):
        raise ValueError('Expected previous value and text required')
    row=conn.execute(f'SELECT {column} FROM {table} WHERE id=?',(data['id'],)).fetchone()
    if row is None:raise ChangeConflict('Missing target')
    profile=json.loads(row[0])
    field=data['field']
    if field not in profile or profile[field]!=result['expectedValue']:
        raise ChangeConflict('Stale or missing previous value')
    before=profile[field]
    profile[field]=result['value']
    encode=lambda v:json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False)
    conn.execute(f'UPDATE {table} SET {column}=? WHERE id=?',(encode(profile),data['id']))
    conn.execute('CREATE TABLE IF NOT EXISTS domain_field_history(candidate_id TEXT PRIMARY KEY NOT NULL, entity_id TEXT NOT NULL, field TEXT NOT NULL, before_value TEXT NOT NULL, after_value TEXT NOT NULL, evidence TEXT NOT NULL, decision TEXT NOT NULL)')
    conn.execute('INSERT INTO domain_field_history VALUES (?,?,?,?,?,?,?)',(change['candidateId'],data['id'],field,encode(before),encode(result['value']),encode(result['evidence']),encode(change['decision'])))

def write_artist(conn,change):
    from .unified_registry import get_entity,edit_entity_in_transaction
    data=change['payload']
    result=data['result']
    kind=data['kind']
    field=data['field']
    if kind!='person' or field not in {'birthDate','birthDatePrecision','legalNames','nationalities','birthPlace','gender'}:
        raise ValueError('Unsupported artist field')
    if 'expectedValue' not in result:raise ValueError('Expected previous value required')
    entity=get_entity(conn,kind,data['id'])
    records=entity['profile'].get('legacy_records',[])
    encode=lambda v:json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False)
    if not records or any(encode(r['profile'].get(field))!=encode(result['expectedValue']) for r in records):
        raise ChangeConflict('Artist previous values disagree or are stale')
    source=result.get('registrySource')
    if not isinstance(source,dict):raise ValueError('Explicit registry source required')
    edit_entity_in_transaction(conn,kind,data['id'],field,result['value'],source)
    conn.execute('CREATE TABLE IF NOT EXISTS domain_field_history(candidate_id TEXT PRIMARY KEY NOT NULL, entity_id TEXT NOT NULL, field TEXT NOT NULL, before_value TEXT NOT NULL, after_value TEXT NOT NULL, evidence TEXT NOT NULL, decision TEXT NOT NULL)')
    conn.execute('INSERT INTO domain_field_history VALUES (?,?,?,?,?,?,?)',(change['candidateId'],data['id'],field,encode(result['expectedValue']),encode(result['value']),encode(result['evidence']),encode(change['decision'])))
