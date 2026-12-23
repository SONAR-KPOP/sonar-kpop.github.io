"""Read-only federated search; no cross-database joins or canonical writes."""
import json
import unicodedata
from contextlib import closing
import sqlite3
from pathlib import Path

def normalize(value):
    return ' '.join(unicodedata.normalize('NFKC',value).casefold().split())

def korean(value):
    return any('가'<=c<='힣' for c in value)

def search(paths,query,limit=50):
    q=normalize(query)
    if not q or type(limit) is not int or not 1<=limit<=500:raise ValueError('Invalid search')
    hits=[]
    def add(domain,kind,eid,primary,names):
        names=list(dict.fromkeys(n for n in [primary,*names] if isinstance(n,str) and n.strip()))
        matches=[n for n in names if q in normalize(n) or q==normalize(eid)]
        if not matches:return
        score=min(0 if normalize(n)==q else 1 if normalize(n).startswith(q) else 2 for n in matches)
        display=next((n for n in names if korean(n)),primary or names[0])
        hits.append((score,not korean(display),normalize(display),eid,{'domain':domain,'kind':kind,'id':eid,'name':display,'matchedNames':matches}))
    for row in iter_names(paths):add(*row)
    return [r[-1] for r in sorted(hits,key=lambda r:r[:4])[:limit]]

def iter_names(paths):
    for domain in ('artist','project','music','youtube'):
        with closing(sqlite3.connect(Path(paths[domain]).resolve().as_uri()+'?mode=ro',uri=True)) as conn:
            if domain=='artist':
                for eid,name,raw in conn.execute('SELECT id,name,names FROM unified_persons'):
                    yield (domain,'person',eid,name,[n['name'] for n in json.loads(raw) if n.get('type')=='stage'])
                for eid,name,raw in conn.execute('SELECT id,name,names FROM unified_groups'):
                    yield (domain,'group',eid,name,json.loads(raw))
            elif domain=='project':
                for eid,name in conn.execute('SELECT project_id,name FROM projects'):yield (domain,'project',eid,name,[])
            elif domain=='music':
                for table,kind in [('songs','song'),('releases','release')]:
                    for eid,name in conn.execute('SELECT id,title FROM '+table):yield (domain,kind,eid,name,[])
            else:
                for table,kind in [('videos','video'),('channels','channel')]:
                    for eid,raw in conn.execute('SELECT id,payload FROM '+table):
                        yield (domain,kind,eid,json.loads(raw).get('title'),[])

def rebuild_index(conn,paths):
    """Derived index; rebuild offline after source changes."""
    if conn.in_transaction:raise ValueError('Idle index connection required')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('CREATE TABLE IF NOT EXISTS search_names(domain TEXT,kind TEXT,id TEXT,display TEXT,name TEXT,normalized TEXT,PRIMARY KEY(domain,kind,id,name))')
        conn.execute('CREATE INDEX IF NOT EXISTS search_normalized ON search_names(normalized)')
        conn.execute('DELETE FROM search_names')
        for domain,kind,eid,primary,aliases in iter_names(paths):
            names=list(dict.fromkeys(n for n in [primary,*aliases] if isinstance(n,str) and n.strip()))
            if not names:continue
            display=next((n for n in names if korean(n)),names[0])
            conn.executemany('INSERT INTO search_names VALUES (?,?,?,?,?,?)',[(domain,kind,eid,display,n,normalize(n)) for n in names])
    return conn.execute('SELECT COUNT(*) FROM search_names').fetchone()[0]

def search_index(conn,query,limit=50):
    q=normalize(query)
    if not q or type(limit) is not int or not 1<=limit<=500:raise ValueError('Invalid search')
    rows=conn.execute('SELECT domain,kind,id,display,name,normalized FROM search_names WHERE instr(normalized,?)>0 OR id=?',(q,query)).fetchall()
    hits={}
    for domain,kind,eid,display,name,n in rows:
        key=(domain,kind,eid)
        score=0 if n==q or eid==query else 1 if n.startswith(q) else 2
        if key not in hits:hits[key]=[score,not korean(display),normalize(display),eid,{'domain':domain,'kind':kind,'id':eid,'name':display,'matchedNames':[]}]
        hits[key][0]=min(hits[key][0],score)
        hits[key][-1]['matchedNames'].append(name)
    return [r[-1] for r in sorted(hits.values(),key=lambda r:r[:4])[:limit]]

def refresh_entity(conn,paths,domain,kind,eid):
    """Replace one entity's derived names; caller schedules affected IDs."""
    specs={('artist','person'):('unified_persons','id','name','names'),
           ('artist','group'):('unified_groups','id','name','names'),
           ('project','project'):('projects','project_id','name',None),
           ('music','song'):('songs','id','title',None),
           ('music','release'):('releases','id','title',None),
           ('youtube','video'):('videos','id','payload',None),
           ('youtube','channel'):('channels','id','payload',None)}
    table,key,column,aliases=specs[(domain,kind)]
    if conn.in_transaction:raise ValueError('Idle index connection required')
    with closing(sqlite3.connect(Path(paths[domain]).resolve().as_uri()+'?mode=ro',uri=True)) as source:
        row=source.execute(f'SELECT {column}'+(','+aliases if aliases else '')+f' FROM {table} WHERE {key}=?',(eid,)).fetchone()
    names=[]
    if row:
        primary=json.loads(row[0]).get('title') if domain=='youtube' else row[0]
        extra=json.loads(row[1]) if aliases else []
        if kind=='person':extra=[n['name'] for n in extra if n.get('type')=='stage']
        names=list(dict.fromkeys(n for n in [primary,*extra] if isinstance(n,str) and n.strip()))
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM search_names WHERE domain=? AND kind=? AND id=?',(domain,kind,eid))
        if names:
            display=next((n for n in names if korean(n)),names[0])
            conn.executemany('INSERT INTO search_names VALUES (?,?,?,?,?,?)',[(domain,kind,eid,display,n,normalize(n)) for n in names])
    return len(names)
