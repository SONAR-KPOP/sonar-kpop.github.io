"""Non-destructive full-catalog coverage and person identity candidate audit."""
import argparse
import itertools
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from .registry import CONFIG
from .member_history import extend
from .reviewed_people import annotate, policy
from .owner_profile_decisions import apply, mask_nonpublic
from .person_identity import values, stage_names
from .registry_names import norm, latin_key, variants, legal_strings
from .virtual_policy import is_virtual

LEGAL = ('legalName','legalNames','birthName','legalNameHistory','formerLegalNames')
PRESS = {'isplus.com','mk.co.kr','hankyung.com','sports.donga.com','donga.com','chosun.com','joongang.co.kr','newsis.com','yna.co.kr','news.nate.com','news.naver.com','entertain.naver.com','enews.imbc.com','joynews24.com','edaily.co.kr','osen.co.kr','starnewskorea.com','sports.khan.co.kr','khan.co.kr','tenasia.co.kr','heraldcorp.com','asiae.co.kr','newsen.com','xportsnews.com','etoday.co.kr','news1.kr','oricon.co.jp','natalie.mu','modelpress.jp','danmee.jp','billboard.com','scmp.com','sina.com.cn'}
def sources(m):
    observations=[m.get('profileSources',{}).get('legalNames',{}),*m.get('legalNameHistory',[]),*m.get('fieldEvidence',{}).get('legalNames',[])]
    return sorted({u for e in observations if isinstance(e,dict) for u in [e.get('sourceUrl'),*(e.get('sourceUrls') or [])] if isinstance(u,str) and u.startswith('https://')})

def press(u):
    host=(urlsplit(u).hostname or '').lower()
    return any(host==d or host.endswith('.'+d) for d in PRESS)

def foreign(m):
    n=m.get('nationalities') or []
    names=m.get('legalNames') or {}
    return bool(any(x!='KR' for x in n) or (isinstance(names,dict) and any(k.split('-')[0] in ('ja','zh','th','vi','ru','id','ms','my','km','tl') for k in names)))

def records(bundles):
    out=[]
    for g in bundles:
        rows=[('member:'+m['id'],m) for m in g.get('members',[])]
        if g.get('artistType')=='solo':
            rows.append(('artist:'+g['id'],{**g.get('personProfile',{}),'id':g['id'],'name':g['name'],'aliases':g.get('aliases',[]),'reviewedMemberId':g.get('reviewedMemberId')}))
        for key,m in rows:
            if is_virtual(g,m) or m.get('legalNameStatus')=='not_applicable': continue
            ln=legal_strings(m)
            # Original text and language tags retained for review, never equate script variants automatically.
            stage=set().union(*(variants(s) for s in [m.get('name'),*(m.get('aliases') or [])]))
            stage.update(stage_names(m))
            names=set().union(*(variants(s) for s in ln)) if ln else set()
            urls=sources(m) if ln else []
            out.append(dict(key=key,group=g['name'],groupId=g['id'],stage=m.get('name'),aliases=m.get('aliases',[]),birthDate=m.get('birthDate'),nationalities=m.get('nationalities',[]),foreign=foreign(m),legalNames=m.get('legalNames') if ln else None,legalVariants=ln,nameStatus=m.get('legalNameStatus') or ('registered' if ln else 'unconfirmed'),nameSources=urls,articleCandidates=[u for u in urls if press(u)],career=[x.get('groupId') for x in m.get('membershipHistory',[]) if x.get('groupId')],personKey=('member:'+m['reviewedMemberId']) if m.get('reviewedMemberId') else key,_stage=stage,_legal=names))
    return out

def group_coverage(bundles):
    member_index={m['id']:m for g in bundles for m in g.get('members',[])}
    career_index=defaultdict(set)
    for mid,m in member_index.items():
        for career in m.get('membershipHistory',[]):
            if career.get('groupId'):
                career_index[career['groupId']].add(mid)
    out=[]
    for g in bundles:
        if g.get('artistType','group')=='solo': continue
        owned=g.get('members',[])
        roster=g.get('memberRoster') or {}
        entries=roster.get('entrySources',[])
        refs=set(g.get('relatedMemberIds',[]))|{e['memberId'] for e in entries if e.get('memberId')}|career_index[g['id']]
        linked=[member_index[i] for i in refs if i in member_index]
        people={m['id']:m for m in [*owned,*linked]}
        labels={norm(x) for m in people.values() for x in [m.get('name'),*(m.get('aliases') or [])] if x}
        names=[x if isinstance(x,str) else x.get('name','') for k in ('current','former','linked') for x in roster.get(k,[])]
        matched_entries={norm(e.get('name')) for e in entries if e.get('memberId') in member_index}
        missing=[x for x in names if norm(x) not in labels|matched_entries]
        unresolved=sorted(refs-set(member_index))
        if not people:
            reason='pending_identity' if names or entries or unresolved else 'no_member_record'
        elif missing or unresolved:
            reason='roster_gap'
        elif not owned:
            reason='linked_only'
        elif not names:
            reason='roster_derivable'
        else:
            continue
        out.append(dict(id=g['id'],group=g['name'],category=g.get('gender'),status=g.get('groupStatus'),debutYear=g.get('debutYear'),owned=len(owned),linked=len(people)-len(owned),rosterCount=len(names),missingRosterNames=missing,unresolvedIds=unresolved,sourceDocuments=g.get('sourceDocuments',[]),categoryReason=reason))
    return out

def candidates(rows, excluded):
    buckets=defaultdict(set)
    for i,r in enumerate(rows):
        for v in r['_legal']: buckets['legal:'+v].add(i)
        for v in r['_stage']: buckets['stage:'+v].add(i)
        if r['birthDate'] and len(r['birthDate'])==10: buckets['date:'+r['birthDate']].add(i)
    pairs=set()
    for b in buckets.values(): pairs.update(itertools.combinations(sorted(b),2))
    out=[]
    for i,j in pairs:
        a,b=rows[i],rows[j]
        if a['personKey']==b['personKey'] or frozenset((a['key'],b['key'])) in excluded: continue
        legal=sorted(a['_legal']&b['_legal']); stage=sorted(a['_stage']&b['_stage'])
        ad,bd=a['birthDate'],b['birthDate']
        same=bool(ad and bd and len(ad)==len(bd)==10 and ad==bd)
        conflict=bool(ad and bd and not (ad.startswith(bd) or bd.startswith(ad)))
        foreign_pair=(a['foreign'] or b['foreign']) and (not a['nationalities'] or not b['nationalities'] or bool(set(a['nationalities'])&set(b['nationalities'])))
        careers=bool(set(a['career']+[a['groupId']])&set(b['career']+[b['groupId']]))
        if legal and same: cat='same_name_and_date'
        elif same and (stage or careers): cat='date_and_stage_or_career'
        elif legal and not conflict: cat='name_match_date_missing_or_partial'
        elif same and foreign_pair: cat='foreign_date_same_name_variant_review'
        elif legal and conflict: cat='same_name_date_conflict'
        elif stage and same: cat='date_and_stage_or_career'
        else: continue
        out.append(dict(category=cat,legalMatches=legal,stageMatches=stage,careerOverlap=careers,a={k:v for k,v in a.items() if not k.startswith('_')},b={k:v for k,v in b.items() if not k.startswith('_')}))
    order=['same_name_and_date','date_and_stage_or_career','name_match_date_missing_or_partial','foreign_date_same_name_variant_review','same_name_date_conflict']
    return sorted(out,key=lambda x:(order.index(x['category']),x['a']['group'],x['b']['group'],x['a']['key'],x['b']['key']))

def missing_native(r):
    scripts={'JP':r'[\u3040-\u30ff\u3400-\u9fff]','CN':r'[\u3400-\u9fff]','TW':r'[\u3400-\u9fff]','HK':r'[\u3400-\u9fff]','TH':r'[\u0e00-\u0e7f]','RU':r'[\u0400-\u04ff]'}
    patterns=[scripts[n] for n in r['nationalities'] if n in scripts]
    return bool(r['legalVariants'] and patterns and not any(re.search(p,x) for p in patterns for x in r['legalVariants']))

def audit(bundles, rules):
    rows=records(bundles)
    gaps=group_coverage(bundles)
    pairs=candidates(rows,{frozenset(x) for x in rules.get('separate',[])})
    named=[r for r in rows if r['legalVariants']]
    no_article=[{k:v for k,v in r.items() if not k.startswith('_')} for r in named if not r['articleCandidates']]
    foreign_rows=[r for r in rows if r['foreign']]
    unique={r['personKey'] for r in rows}
    return dict(summary=dict(records=len(rows),uniqueAfterReviewedLinks=len(unique),memberRecords=sum(r['key'].startswith('member:') for r in rows),soloRecords=sum(r['key'].startswith('artist:') for r in rows),groups=sum(g.get('artistType','group')!='solo' for g in bundles),coverageCategories=dict(Counter(g['categoryReason'] for g in gaps)),identityCandidateCategories=dict(Counter(p['category'] for p in pairs)),foreignRecords=len(foreign_rows),foreignMissingOriginalName=sum(missing_native(r) for r in foreign_rows),named=len(named),withPressDomainCandidate=len(named)-len(no_article),withoutPressDomainCandidate=len(no_article)),groupCoverage=gaps,identityCandidates=pairs,withoutPressDomainCandidate=no_article,foreignProfiles=[{k:v for k,v in r.items() if not k.startswith('_')} for r in foreign_rows])

def prepare_catalog(config):
    bundles=[json.loads(f.read_text(encoding='utf8')) for f in sorted((config/'groups').glob('*.json'))]
    rules=policy(config);annotate(bundles,rules)
    result=apply(bundles,config);extend(bundles,config);mask_nonpublic(bundles)
    return bundles,rules,result

def main():
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,default=CONFIG);p.add_argument('--output',type=Path,required=True);p.add_argument('--with-roster',action='store_true');a=p.parse_args()
    bundles,rules,result=prepare_catalog(a.config)
    report=audit(bundles,rules);report['application']=result
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('SONAR_CATALOG_AUDIT='+json.dumps(report['summary'],ensure_ascii=False,separators=(',',':')))
    print('SONAR_FOREIGN_NATIVE_GAPS='+json.dumps([brief for brief in report['foreignProfiles'] if missing_native(brief)],ensure_ascii=False,separators=(',',':')))
    print('SONAR_EMPTY_GROUPS='+json.dumps([[g['id'],g['group'],g['category'],g['debutYear']] for g in report['groupCoverage'] if g['categoryReason']=='no_member_record'],ensure_ascii=False,separators=(',',':')))
    def brief(r): return {k:r[k] for k in ('key','group','stage','birthDate','legalVariants','nationalities','nameSources')}
    for cat in report['summary']['identityCandidateCategories']:
        print('SONAR_IDENTITY_'+cat+'='+json.dumps([{'a':brief(x['a']),'b':brief(x['b'])} for x in report['identityCandidates'] if x['category']==cat][:30],ensure_ascii=False,separators=(',',':')))
    if a.with_roster:
        from .roster_person_match import run
        run(bundles)
if __name__=='__main__':main()
