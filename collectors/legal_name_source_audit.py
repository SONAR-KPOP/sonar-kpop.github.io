"""Targeted, resumable legal-name source audit. No registry mutation."""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from datetime import date
from urllib.parse import unquote
from .owner_profile_decisions import apply, mask_nonpublic, name_reconciliation
from .member_history import extend
from .dump_markdown import soup, profile_candidates, clean
from .namuwiki_register import Documents, ref, normalized

CURRENT = {'본명','성명','실명','출생명','법적이름','법적성명','birthname','realname','legalname','fullname'}
GENERIC = {'이름','name','성함'}
FORMER = {'이전이름','이전본명','개명전','개명전이름','구본명','구명','예전이름','formername'}
PRIVATE = re.compile(r'^(?:본명\s*)?(?:비공개|미공개|불명|미상|알\s*수\s*없음|공개되지\s*않음|unknown|undisclosed|not disclosed)[.\s]*$',re.I)
def norm(s):return re.sub(r'[^\w]','',str(s or '').casefold())
def profile_extract(text):
    # Stop at the first narrative section, never read other people in a navigation table.
    prefix=re.split(r'(?m)^##\s',text,maxsplit=1)[0]
    parsed=soup(prefix)
    fields=[]
    for table in parsed.find_all('table'):
        for row in table.find_all('tr',recursive=False) + [r for body in table.find_all('tbody',recursive=False) for r in body.find_all('tr',recursive=False)]:
            cells=row.find_all(['td','th'],recursive=False)
            if len(cells)!=2:continue
            label=norm(clean(cells[0].get_text(' ',strip=True)))
            if label not in CURRENT|GENERIC|FORMER:continue
            value=clean(cells[1].get_text(' ',strip=True)).strip()
            if not value or len(value)>180:continue
            fields.append({'label':label,'value':value,'kind':'current' if label in CURRENT else 'generic' if label in GENERIC else 'former'})
    # Deduplicate repeated nested table displays.
    fields=list({(f['label'],f['value']):f for f in fields}.values())
    facts=profile_candidates(prefix,person=True)
    return fields,facts
def groups_in(text, groups):
    # Explicit affiliation labels or link in the introduction, not footer transclusions.
    prefix=re.split(r'(?m)^##\s',text,maxsplit=1)[0]
    from .dump_markdown import document_links
    links={norm(x.split('(')[0]) for x in document_links(prefix)}
    names={norm(x) for x in groups if x and len(norm(x))>=2}
    if names & links:return True
    for row in soup(prefix).find_all('tr'):
        cells=row.find_all(['td','th'],recursive=False)
        if len(cells)!=2:continue
        if norm(cells[0].get_text(' ',strip=True)) in {'소속그룹','그룹','소속','전소속그룹','소속팀'}:
            value=norm(cells[1].get_text(' ',strip=True))
            if any(len(n)>=3 and n in value for n in names):return True
    return False
def match_date(stored,observed):
    if not stored or not observed:return 'missing'
    return 'match' if str(observed).startswith(str(stored)) else 'conflict'
def source_review(row,title,text,group_names,linked):
    fields,facts=profile_extract(text)
    birth=match_date(row.get('birthDate'),facts.get('birthDate'))
    affiliation=groups_in(text,group_names)
    candidates=[f for f in fields if f['kind']!='former' and not PRIVATE.fullmatch(f['value'])]
    names={norm(f['value']) for f in candidates}
    private=any(PRIVATE.fullmatch(f['value']) for f in fields if f['kind']!='former')
    identity=linked and birth=='match' and affiliation
    status='birth_conflict' if birth=='conflict' else 'candidate_identity' if (candidates or private) and not identity else 'conflict' if len(names)>1 or (private and candidates) else 'explicit_private' if private else 'explicit_name' if candidates else 'no_name_label'
    return {'title':title,'url':ref(title),'fields':fields,'birthDate':facts.get('birthDate'),'birthMatch':birth,'affiliationMatch':affiliation,'linkedRegistryId':linked,'status':status}
def main():
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,default=Path('config'));p.add_argument('--output',type=Path,required=True);p.add_argument('--cache',type=Path,default=Path('work/legal-name-audit'));p.add_argument('--online',action='store_true');p.add_argument('--shard',type=int,default=0);p.add_argument('--shards',type=int,default=1);a=p.parse_args()
    bundles=[json.loads(f.read_text(encoding='utf8')) for f in sorted((a.config/'groups').glob('*.json'))]
    apply(bundles,a.config);extend(bundles,a.config);mask_nonpublic(bundles)
    rows=name_reconciliation(bundles,a.config)['missingNames']
    teams={g['id']:g for g in bundles}
    members={m['id']:m for g in bundles for m in g.get('members',[])}
    index=json.loads((a.config.parent/'reports'/'namuwiki-registration.json').read_text(encoding='utf8'))
    titles=defaultdict(list)
    for title,entry in index['members'].items():
        if entry.get('memberId') and entry.get('status')=='checked' and entry.get('sourceUrl'):
            canonical=unquote(entry['sourceUrl'].split('/w/',1)[-1])
            titles[entry['memberId']].append(canonical)
    rows=sorted(rows,key=lambda r:(not bool(r['priorArchiveCategory']),r['groupId'],r['id']))[a.shard::a.shards]
    out={'source':'2026-08-29 NamuWiki rendered SQLite; exact member ID, birth and affiliation checked','checkedAt':'2026-12-21','shard':a.shard,'shards':a.shards,'rows':[]}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.cache.mkdir(parents=True,exist_ok=True)
    def save():
        out['summary']=dict(Counter(r['status'] for r in out['rows']))
        a.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    for r in rows:
        choices=list(dict.fromkeys(titles.get(r['id'],[])))
        print('NAME_TARGET='+json.dumps([r['id'],r['group'],r['stage'],r.get('birthDate'),choices[:2],r['candidates']['directoryName']],ensure_ascii=False),flush=True)
    source=json.loads((a.config/'namuwiki-latest-sqlite.json').read_text(encoding='utf8'))
    try: docs=Documents(a.cache,source,a.online,budget=128*1024**2)
    except Exception as exc:
        for r in rows:out['rows'].append({**r,'status':'source_unavailable','error':str(exc)})
        save();print('NAME_AUDIT_SUMMARY='+json.dumps(out['summary']),flush=True);return
    try:
        for start in range(0,len(rows),12):
            batch=rows[start:start+12]
            wanted=list(dict.fromkeys(t for r in batch for t in titles.get(r['id'],[])))
            try:docs.prefetch(wanted)
            except Exception as exc:print('SOURCE_BATCH_ERROR',str(exc),flush=True)
            for r in batch:
                m=members[r['id']]; gids={r['groupId']}|{h['groupId'] for h in m.get('membershipHistory',[]) if h.get('groupId') in teams}
                group_names=[name for gid in gids if gid in teams for name in [teams[gid]['name'],*teams[gid].get('aliases',[]),teams[gid].get('nameKo'),teams[gid].get('nameEn')] if name]
                observations=[]
                for title in list(dict.fromkeys(titles.get(r['id'],[])))[:3]:
                    try:
                        body=docs.get(title)
                        if not body:observations.append({'title':title,'url':ref(title),'status':'not_found'});continue
                        observations.append(source_review(r,title,body,group_names,True))
                    except Exception as exc:observations.append({'title':title,'url':ref(title),'status':'source_unavailable','error':str(exc)})
                statuses={o['status'] for o in observations}
                # A positive label is still awaiting language normalization / independent review.
                positives=[o for o in observations if o['status']=='explicit_name']
                values={norm(f['value']) for o in positives for f in o['fields'] if f['kind']!='former'}
                if len(values)>1 or 'conflict' in statuses or ('explicit_private' in statuses and positives):status='conflict'
                elif 'birth_conflict' in statuses:status='birth_conflict'
                elif positives:status='explicit_name'
                elif 'explicit_private' in statuses:status='explicit_private'
                elif 'candidate_identity' in statuses:status='candidate_identity'
                elif not observations:status='no_individual_document'
                elif statuses=={'source_unavailable'}:status='source_unavailable'
                else:status='no_confirmed_name'
                out['rows'].append({**r,'status':status,'observations':observations})
                print('NAME_RESULT='+json.dumps([r['id'],status,[(o.get('title'),o.get('fields'),o.get('status')) for o in observations]],ensure_ascii=False),flush=True)
            save();print('NAME_AUDIT_PROGRESS='+json.dumps({'processed':len(out['rows']),'total':len(rows),'status':out['summary']}),flush=True)
    finally:docs.close();save()
    print('NAME_AUDIT_SUMMARY='+json.dumps(out['summary']),flush=True)
if __name__=='__main__':main()
