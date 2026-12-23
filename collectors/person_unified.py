"""Single-person read projection. Legacy records remain authoritative during migration."""
import hashlib
import json
from .registry_names import legal_strings
from .person_identity import stage_names

SCHEMA = """
CREATE TABLE IF NOT EXISTS unified_persons (
 id TEXT PRIMARY KEY, name TEXT, names TEXT NOT NULL,
 gender TEXT, birth_date TEXT, nationalities TEXT NOT NULL,
 activities TEXT NOT NULL, agencies TEXT NOT NULL, profile TEXT NOT NULL,
 status TEXT, verification TEXT NOT NULL, updated_at TEXT
);
"""
def encode(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def stable_id(*parts):
    return hashlib.sha256(encode(parts).encode()).hexdigest()[:24]

def refresh_person(conn,pid):
    records=[(owner,legacy,json.loads(payload)) for owner,legacy,payload in conn.execute(
        'SELECT owner_id,legacy_id,payload FROM person_profiles WHERE person_id=? ORDER BY owner_id,legacy_id',(pid,))]
    if not records:
        conn.execute('DELETE FROM unified_persons WHERE id=?',(pid,))
        return
    names={}; activities=[]; agencies={}; nations={}; verification={}; conflicts={}
    def add_name(value,kind):
        if not isinstance(value,str) or not value.strip():return None
        value=value.strip()
        nid=stable_id(pid,kind,value)
        names[nid]={'id':nid,'name':value,'type':kind}
        return nid
    def unique_field(key):
        values={encode(r[key]):r[key] for _,_,r in records if r.get(key) is not None and r.get(key)!=''}
        if len(values)>1:conflicts[key]=list(values.values())
        return next(iter(values.values())) if len(values)==1 else None
    for owner,legacy,r in records:
        for n in stage_names(r):add_name(n,'stage')
        add_name(r.get('name'),'stage')
        for n in legal_strings({k:v for k,v in r.items() if k not in ('legalNameHistory','formerLegalNames')}):add_name(n,'legal')
        for n in legal_strings({'formerLegalNames':r.get('formerLegalNames',[]),'legalNameStatus':r.get('legalNameStatus')}):add_name(n,'former_legal')
        for n in r.get('nationalities') or [] if isinstance(r.get('nationalities'),list) else []:nations[encode(n)]=n
        for a in r.get('agencyHistory') or []:agencies[encode(a)]=a
        verification[legacy]={'ownerId':owner,'sources':r.get('profileSources',{}),'legalNameStatus':r.get('legalNameStatus')}
    owner_names={}
    for owner,legacy,r in records:
        if isinstance(r.get('name'),str):owner_names.setdefault(owner,set()).add(r['name'])
    for owner,artist,kind,status,raw in conn.execute('SELECT owner_id,artist_id,kind,status,evidence FROM activity_index WHERE person_id=? ORDER BY owner_id,artist_id,kind,evidence',(pid,)):
        e=json.loads(raw)
        explicit=e.get('stageName') or e.get('activityName')
        # Owner profile name is evidence only for the owning activity, never another group.
        if not explicit and artist==owner and e.get('origin') in ('owner','solo'):
            candidates={r.get('name') for o,_,r in records if o==owner and isinstance(r.get('name'),str)}
            if len(candidates)==1:explicit=next(iter(candidates))
        if not explicit and kind=='group' and len(owner_names.get(artist,set()))==1:
            explicit=next(iter(owner_names[artist]))
        nid=add_name(explicit,'stage')
        activities.append({'id':stable_id(pid,owner,artist,kind,e),'artist_id':artist,'type':kind,'name_id':nid,'status':status,'evidence':e})
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_participants'").fetchone():
        for project,outcome,evidence,status in conn.execute(
            'SELECT p.project_id,p.outcome,p.evidence,j.status FROM project_participants p JOIN projects j ON j.project_id=p.project_id WHERE p.person_id=? ORDER BY p.project_id',(pid,)):
            activities.append({'id':stable_id(pid,'project',project),'artist_id':project,'type':'project','name_id':None,'status':'unknown','project_status':status,'role':'participant','outcome':outcome,'evidence':evidence})
    # Consolidate only explicitly identical dated episodes; undated evidence stays separate.
    merged={}
    for a in activities:
        e=a['evidence']
        if not isinstance(e,dict):
            merged[a['id']]=a
            continue
        start=e.get('startDate') or e.get('start')
        end=e.get('endDate') or e.get('end')
        a['start']=start
        a['end']=end
        if not start:
            merged[a['id']]=a
            continue
        key=stable_id(pid,a['type'],a['artist_id'],start,end,a['status'],a['name_id'])
        if key not in merged:
            merged[key]={**a,'id':key,'evidence':[e]}
        elif e not in merged[key]['evidence']:
            merged[key]['evidence'].append(e)
    activities=list(merged.values())
    profile={'legacy_records':[{'owner_id':o,'legacy_id':l} for o,l,r in records]}
    gender=unique_field('gender'); birth=unique_field('birthDate'); status=unique_field('activityStatus')
    verification['conflicts']=conflicts
    primary=unique_field('name')
    conn.execute('INSERT OR REPLACE INTO unified_persons VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
        (pid,primary,encode(list(names.values())),gender,birth,encode(list(nations.values())),encode(activities),encode(list(agencies.values())),encode(profile),status,encode(verification),None))

def refresh_all(conn):
    conn.execute('DELETE FROM unified_persons')
    for (pid,) in conn.execute('SELECT DISTINCT person_id FROM person_profiles ORDER BY person_id').fetchall():
        refresh_person(conn,pid)
