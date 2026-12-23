"""Offline candidate-to-person reconciliation; never merges on name alone."""
import json
import sqlite3
from collections import defaultdict, Counter
from pathlib import Path
from .catalog_identity_audit import records, variants, group_coverage, prepare_catalog
from .registry import CONFIG
from .reviewed_people import annotate, policy
from .owner_profile_decisions import apply, mask_nonpublic
from .member_history import extend

def reconcile(groups, people, gaps, *, lookup=None):
    if lookup is None:
        index=defaultdict(dict)
        for p in people:
            for name in p['_stage'] | p['_legal']:
                index[name][p['key']]=p
        lookup=lambda name:index[name].values()
    rows=[]
    for g in groups:
        if g['groupId'] not in gaps: continue
        for name in g['memberNameCandidates']:
            hits={}
            for v in variants(name): hits.update((p['key'],p) for p in lookup(v))
            by_person=defaultdict(list)
            for p in sorted(hits.values(),key=lambda p:p['key']): by_person[p['personKey']].append(p)
            matches=[]
            for key, profiles in sorted(by_person.items()):
                matches.append(dict(personKey=key, profiles=[dict(key=p['key'],groupId=p['groupId'],stage=p['stage'],birthDate=p['birthDate'],career=p['career']) for p in profiles]))
            status='no_name_match' if not matches else 'single_name_candidate' if len(matches)==1 else 'ambiguous_name_candidates'
            rows.append(dict(groupId=g['groupId'],name=name,status=status,matches=matches,rosterEvidence=g['rosterEvidence']))
    return dict(summary=dict(Counter(r['status'] for r in rows)),total=len(rows),rows=rows)

def reconcile_sql(groups,people,gaps):
    """Index prepared, privacy-filtered records using the exact legacy name variants."""
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE names (name TEXT, profile_key TEXT, PRIMARY KEY(name,profile_key))')
        profiles={p['key']:p for p in people}
        db.executemany('INSERT OR IGNORE INTO names VALUES (?,?)',
            ((name,p['key']) for p in people for name in p['_stage']|p['_legal']))
        def lookup(name):
            return [profiles[k] for (k,) in db.execute('SELECT profile_key FROM names WHERE name=? ORDER BY profile_key',(name,))]
        return reconcile(groups,people,gaps,lookup=lookup)

def pending_groups(groups,bundles):
    """Keep unresolved candidates even after the first member is registered."""
    by_group={g['id']:g for g in bundles}
    linked=defaultdict(set)
    members={m['id']:m for g in bundles for m in g.get('members',[])}
    def add(gid,m):
        for name in [m.get('name'),*(m.get('aliases') or [])]:
            if name:linked[gid].update(variants(name))
    for gid,g in by_group.items():
        for m in g.get('members',[]):
            add(gid,m)
            for h in m.get('membershipHistory',[]):
                if h.get('groupId'):add(h['groupId'],m)
        for e in (g.get('memberRoster') or {}).get('entrySources',[]):
            if e.get('memberId') in members:
                add(gid,members[e['memberId']])
                if e.get('name'):linked[gid].update(variants(e['name']))
        for mid in g.get('relatedMemberIds',[]):
            if mid in members:add(gid,members[mid])
    result=[]
    for g in groups:
        gid=g['groupId']
        if gid not in by_group:continue
        names=[n for n in g['memberNameCandidates'] if not (variants(n)&linked[gid])]
        if names:result.append({**g,'memberNameCandidates':names})
    return result

def run(bundles):
    root=Path(__file__).resolve().parents[1]
    queue=json.loads((root/'reports/roster-reconciliation-105-20261222.json').read_text(encoding='utf8'))
    pending=pending_groups(queue['groups'],bundles)
    gaps={g['groupId'] for g in pending}
    print('SONAR_PENDING_ROSTER='+json.dumps({'groups':len(pending),'candidates':sum(len(g['memberNameCandidates']) for g in pending)}))
    people=records(bundles)
    report=reconcile_sql(pending,people,gaps)
    if report!=reconcile(pending,people,gaps):
        raise RuntimeError('SQL roster candidate parity failure')
    print('SONAR_ROSTER_SQL_PARITY=passed')
    (root/'reports/roster-person-match-20261222.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('SONAR_ROSTER_MATCH='+json.dumps(dict(total=report['total'],summary=report['summary'])))
    for status in ('single_name_candidate','ambiguous_name_candidates','no_name_match'):
        rows=[r for r in report['rows'] if r['status']==status]
        for offset in range(0,len(rows),20):
            batch=rows[offset:offset+20]
            print('SONAR_ROSTER_REVIEW='+json.dumps(dict(status=status,offset=offset,rows=[dict(groupId=r['groupId'],name=r['name'],matches=r['matches']) for r in batch]),ensure_ascii=False,separators=(',',':')))
def main():
    bundles,_,_=prepare_catalog(CONFIG)
    run(bundles)

if __name__=='__main__': main()
