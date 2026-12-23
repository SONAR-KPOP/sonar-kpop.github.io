"""Apply exact-ID owner-reviewed profile decisions without identity merges."""
import argparse
import copy
import json
from collections import Counter
from pathlib import Path

FILENAME = 'owner-profile-decisions.json'

def virtual_members(group_ids, bundles):
    result=set()
    for g in bundles:
        if g['id'] in group_ids:
            result.update(m['id'] for m in g.get('members',[]))
            result.update(e['memberId'] for e in g.get('memberRoster',{}).get('entrySources',[]) if e.get('memberId'))
    return result

def apply_public_names(bundles, config_dir, owner_ids, virtual):
    """Source-verified public names, separate from owner decisions."""
    path=Path(config_dir)/'verified-legal-name-evidence.json'
    if not path.exists():
        return {'applied':0,'unresolved':[]}
    data=json.loads(path.read_text(encoding='utf8'))
    members={m['id']:(g,m) for g in bundles for m in g.get('members',[])}
    applied=[];unresolved=[]
    from .profile_trust import candidate_only
    evidence_path=Path(config_dir)/'member-evidence.json'
    birth_evidence=json.loads(evidence_path.read_text(encoding='utf8')).get('profiles',{}) if evidence_path.exists() else {}
    for d in data['entries']:
        key=d['id']
        if key in owner_ids or key in virtual:
            unresolved.append({'id':key,'reason':'owner-or-virtual-protected'});continue
        pair=members.get(key)
        if not pair:
            unresolved.append({'id':key,'reason':'missing exact ID'});continue
        g,m=pair
        actual_birth=m.get('birthDate')
        date_obs=birth_evidence.get(key,{}).get('birthDate')
        if not actual_birth and date_obs and not candidate_only(date_obs[1]):
            actual_birth=date_obs[0]
        if g['name']!=d['group'] or m.get('name')!=d['stage'] or actual_birth!=d['birthDate']:
            unresolved.append({'id':key,'reason':'group/stage/date mismatch'});continue
        if m.get('legalNameStatus') in ('private','not_applicable') or m.get('legalNames') or m.get('legalNameHistory'):
            unresolved.append({'id':key,'reason':'existing name or protected status'});continue
        evidence={k:d[k] for k in ('sourceUrl','sourceUrls','sourceType','checkedAt','verificationStatus') if k in d}
        if d.get('transcriptionNote'):evidence['transcriptionNote']=d['transcriptionNote']
        if not m.get('birthDate') and date_obs:
            evidence['identityBirthSourceUrl']=date_obs[1]
        m['legalNames']=copy.deepcopy(d['legalNames'])
        m['legalNameStatus']='confirmed'
        m.setdefault('profileSources',{})['legalNames']=evidence
        m.setdefault('fieldEvidence',{}).setdefault('legalNames',[]).append({**evidence,'value':copy.deepcopy(d['legalNames'])})
        if d.get('formerLegalName'):
            m.setdefault('legalNameHistory',[]).append({'value':d['formerLegalName'],'language':'ko','status':'former',**evidence})
        applied.append(key)
    return {'applied':len(applied),'unresolved':unresolved}

def apply(bundles, config_dir):
    path=Path(config_dir)/FILENAME
    if not path.exists():return {'applied':0,'unresolved':[]}
    data=json.loads(path.read_text(encoding='utf8'))
    groups={g['id']:g for g in bundles}
    members={m['id']:m for g in bundles for m in g.get('members',[])}
    virtual=virtual_members(set(data.get('virtualGroupIds',[])),bundles)
    applied=[];unresolved=[]
    for d in data['entries']:
        key=d['id']; kind=d['kind']
        if kind=='member':
            record=members.get(key)
            if key in virtual:
                unresolved.append({'id':key,'reason':'virtual excluded'});continue
            labels=[record.get('name'),*record.get('aliases',[])] if record else []
            target=record
        else:
            g=groups.get(key)
            record=g if g and g.get('artistType')=='solo' else None
            labels=[record.get('name'),*record.get('aliases',[])] if record else []
            target=record.get('personProfile',{}) if record else None
        if not record or target is None:
            unresolved.append({'id':key,'reason':'missing exact ID'});continue
        if d.get('groupId') and kind=='member' and record.get('groupId')!=d['groupId']:
            unresolved.append({'id':key,'reason':'group mismatch'});continue
        if d.get('archiveRow') is not None and d['name'].casefold() not in {str(s).casefold() for s in labels if s}:
            unresolved.append({'id':key,'reason':'stage name mismatch'});continue
        expected=d.get('expectedBirthDate'); actual=target.get('birthDate')
        if expected and actual and not (str(expected).startswith(str(actual)) or str(actual).startswith(str(expected))):
            unresolved.append({'id':key,'reason':'birth date mismatch'});continue
        fields=d['fields']
        existing=target.get('legalNames') or {}
        generic=d.get('basis','').startswith('earlier owner category review')
        # Category-level feedback never replaces a distinct existing confirmed value.
        if generic and existing and existing!=fields.get('legalNames'):
            unresolved.append({'id':key,'reason':'already named or conflict'});continue
        if kind=='solo':
            record['personProfile']=target
        for k,v in fields.items():
            if k in ('profileSources','formerLegalName'):continue
            if k in ('birthDate','birthDatePrecision') and target.get('birthDate') and fields.get('birthDate') and not str(fields['birthDate']).startswith(str(target['birthDate'])):
                unresolved.append({'id':key,'reason':'birth date conflict'});continue
            prior=copy.deepcopy(target.get(k)); evidence=fields.get('profileSources',{}).get(k,{})
            if prior!=v:
                event={**evidence,'value':copy.deepcopy(v)}
                if prior is not None:event['previousValue']=prior
                history=target.setdefault('fieldEvidence',{}).setdefault(k,[])
                if event not in history:history.append(event)
            if v is None:target.pop(k,None)
            else:target[k]=copy.deepcopy(v)
            if evidence:target.setdefault('profileSources',{})[k]=copy.deepcopy(evidence)
        if fields.get('formerLegalName'):
            row={'value':fields['formerLegalName'],'language':'ko','status':'former',**fields['profileSources']['legalNames']}
            h=target.setdefault('legalNameHistory',[])
            if row not in h:h.append(row)
        if d['status']=='private':target.pop('legalNameHistory',None)
        applied.append(key)
    public=apply_public_names(bundles,config_dir,{d['id'] for d in data['entries']},virtual)
    for key in virtual:
        if key in members:
            m=members[key]
            m['legalNameStatus']='not_applicable';m['birthDateStatus']='not_applicable'
            # Preserve raw evidence but do not expose fictional data as human legal identity.
            for k in ('legalNames','legalNameHistory','birthDate','birthDatePrecision'):m.pop(k,None)
    return {'applied':len(applied),'unresolved':unresolved,'virtualCount':len(virtual),'publicNames':public}

def mask_nonpublic(bundles):
    for g in bundles:
        for m in [*g.get('members',[]),g.get('personProfile',{})]:
            if m.get('legalNameStatus') in ('private','not_applicable'):
                for k in ('legalNames','legalNameHistory'):m.pop(k,None)
            if m.get('birthDateStatus')=='not_applicable':
                for k in ('birthDate','birthDatePrecision'):m.pop(k,None)

def counts(bundles):
    teams={g['id']:g for g in bundles}
    members={m['id']:m for g in bundles for m in g.get('members',[])}
    solo={g['id']:g.get('personProfile',{}) for g in bundles if g.get('artistType')=='solo'}
    def metric(rs):
        eligible=[m for m in rs.values() if m.get('legalNameStatus')!='not_applicable']
        return {'records':len(rs),'excludedVirtual':len(rs)-len(eligible),'eligible':len(eligible),
                'nameRegistered':sum(bool(m.get('legalNames') or m.get('legalNameHistory')) and m.get('legalNameStatus')!='private' for m in eligible),
                'private':sum(m.get('legalNameStatus')=='private' for m in eligible),
                'birthDate':sum(bool(m.get('birthDate')) for m in eligible),
                'birthDateDay':sum(len(str(m.get('birthDate') or ''))==10 for m in eligible),
                'gender':sum(m.get('gender') in ('m','f','male','female','남성','여성') for m in eligible),
                'genderInferred':sum(m.get('gender') in ('m','f') and m.get('profileSources',{}).get('gender',{}).get('sourceType')=='group-category' for m in eligible),
                'genderFemale':sum(m.get('gender') in ('f','female','여성') for m in eligible),
                'genderMale':sum(m.get('gender') in ('m','male','남성') for m in eligible),
                'genderUnknownByCategory':dict(Counter(teams.get(m.get('groupId'),{}).get('gender','solo') for m in eligible if m.get('gender') not in ('m','f','male','female','남성','여성')))}
    return {'members':metric(members),'solo':metric(solo)}

def name_reconciliation(bundles, config):
    archive=json.loads((Path(config)/'previous-name-candidate-index.json').read_text(encoding='utf8'))
    decisions=json.loads((Path(config)/FILENAME).read_text(encoding='utf8'))
    registration=Path(config).parent/'reports'/'namuwiki-registration.json'
    titles={}
    if registration.exists():
        for title,row in json.loads(registration.read_text(encoding='utf8')).get('members',{}).items():
            if row.get('memberId'):
                titles.setdefault(row['memberId'],[]).append({'title':title,'url':row.get('sourceUrl')})
    owner_ids={d['id'] for d in decisions['entries'] if d['kind']=='member'}
    rows=[]; resolved_archive=Counter(); unknown_gender=[]
    for g in bundles:
        for m in g.get('members',[]):
            mid=m['id']; category=archive['categories'].get(mid)
            if m.get('legalNameStatus')=='not_applicable':
                continue
            if m.get('gender') not in ('m','f','male','female','남성','여성'):
                unknown_gender.append({'id':mid,'group':g['name'],'stage':m['name'],'category':g['gender'],'review':m.get('genderReview') or m.get('affiliationGenderReview')})
            status='private' if m.get('legalNameStatus')=='private' else 'registered' if m.get('legalNames') or m.get('legalNameHistory') else 'unconfirmed'
            if category:
                resolved_archive[status]+=1
            if status!='unconfirmed':
                continue
            obs=m.get('directoryObservation') or {}
            profile_titles=titles.get(mid,[])
            explicit={k:v for k,v in m.get('fieldEvidence',{}).items() if k in ('birthName','realName','legalName','legalNames','fullName') and v}
            candidates={'directoryName':obs.get('fullName'),'directoryUrl':obs.get('sourceUrl'),
                        'profileTitles':profile_titles,'aliases':m.get('aliases',[]),'explicitFieldEvidence':explicit}
            rows.append({'id':mid,'groupId':g['id'],'group':g['name'],'stage':m['name'],
                         'ownerDecision':mid in owner_ids,'priorArchiveCategory':category,
                         'birthDate':m.get('birthDate'),'candidates':candidates})
    summary={'missing':len(rows),'priorArchiveDeclared':archive['declared'],'priorArchiveReadable':archive['readable'],
             'priorArchiveStatus':dict(resolved_archive),'priorArchiveRemaining':sum(bool(r['priorArchiveCategory']) for r in rows),
             'notInReadableArchive':sum(not r['priorArchiveCategory'] for r in rows),'ownerDecisionRemaining':sum(r['ownerDecision'] for r in rows),
             'directoryNameCandidate':sum(bool(r['candidates']['directoryName']) for r in rows),
             'profileTitleCandidate':sum(bool(r['candidates']['profileTitles']) for r in rows),
             'explicitFieldCandidate':sum(bool(r['candidates']['explicitFieldEvidence']) for r in rows),
             'unknownGender':len(unknown_gender),'unknownGenderExamples':unknown_gender[:20]}
    return {'summary':summary,'missingNames':rows,'unknownGender':unknown_gender}

def surname_privacy_candidates(bundles):
    """Read-only triage; short Korean names are not automatically private."""
    import re
    rows=[]
    marker=re.compile(r"성씨.{0,10}(?:미공개|불명|미확인|확인 불가|비공개)|surname.{0,12}(?:unknown|private|undisclosed)|partial_name",re.I)
    for g in bundles:
        records=[('member',m) for m in g.get('members',[])]
        if g.get('artistType')=='solo':
            records.append(('solo',dict(g.get('personProfile',{}),id=g['id'],name=g['name'])))
        for kind,m in records:
            if m.get('legalNameStatus') in ('private','not_applicable'):
                continue
            names=m.get('legalNames') or {}
            if not isinstance(names,dict):
                continue
            found=[]
            for lang,val in names.items():
                if not isinstance(val,str):
                    continue
                if marker.search(val) or re.search(r'^[?？*＊○□]+[가-힣]',val):
                    found.append('explicit_placeholder')
                if lang in ('ko','und','ko-KR') and re.match(r'^[가-힣]{1,2}(?:\s*\(|\s*$)',val):
                    found.append('short_korean_name')
            source=m.get('profileSources',{}).get('legalNames',{})
            if marker.search(str(source.get('note',''))):
                found.append('source_note')
            if found:
                rows.append({'id':m['id'],'kind':kind,'groupId':g['id'],'group':g['name'],'stage':m.get('name'),'legalNames':names,'nationalities':m.get('nationalities',[]),'reasons':sorted(set(found)),'sourceUrl':source.get('sourceUrl'),'note':source.get('note')})
    return rows

def birth_date_gaps(bundles):
    from datetime import date
    rows=[]
    for g in bundles:
        records=[('member',m) for m in g.get('members',[])]
        if g.get('artistType')=='solo':
            records.append(('solo',dict(g.get('personProfile',{}),id=g['id'],name=g['name'])))
        for kind,m in records:
            if m.get('birthDateStatus') in ('not_applicable','private'):
                continue
            value=m.get('birthDate')
            try:
                exact=bool(value and len(str(value))==10 and date.fromisoformat(str(value)))
            except ValueError:
                exact=False
            if not exact:
                rows.append({'id':m['id'],'kind':kind,'groupId':g['id'],'group':g['name'],'stage':m['name'],'birthDate':value,'legalNames':m.get('legalNames'),'source':m.get('profileSources',{}).get('birthDate'),'nameSource':m.get('profileSources',{}).get('legalNames',{}).get('sourceUrl')})
    return rows

def roster_recovery_queue(bundles, config):
    """Stage-name matches aid review; never establish identity by name alone."""
    import re
    def norm(s):
        return re.sub(r'[^\w]','',str(s).casefold())
    index={}
    teams={g['id']:g for g in bundles}
    for g in bundles:
        records=[('member',m) for m in g.get('members',[])]
        if g.get('artistType')=='solo':
            records.append(('solo',dict(g.get('personProfile',{}),id=g['id'],name=g['name'],aliases=g.get('aliases',[]))))
        for kind,m in records:
            names=m.get('legalNames') or {}
            variants=names.values() if isinstance(names,dict) else names if isinstance(names,list) else []
            for name in {n for n in [m['name'],*m.get('aliases',[]),*variants] if isinstance(n,str)}:
                index.setdefault(norm(name),[]).append({'id':m['id'],'kind':kind,'group':g['name'],'stage':m['name'],'birthDate':m.get('birthDate')})
    result=[]
    for f in sorted((Path(config).parent/'reports').glob('catalog-roster-recovery-candidates-128-part-*-20261221.json')):
        for row in json.loads(f.read_text(encoding='utf8'))['groups']:
            g=teams.get(row['groupId'])
            if not g:
                continue
            roster=g.get('memberRoster') or {}
            known={norm(n) for m in g.get('members',[]) for n in [m['name'],*m.get('aliases',[])]} | {norm(n) for n in roster.get('linked',[])}
            candidates=[{'stage':n,'matches':index.get(norm(n),[])} for n in row['memberNameCandidates'] if norm(n) not in known]
            if candidates:
                result.append({'groupId':g['id'],'group':g['name'],'candidates':candidates,'evidence':row.get('rosterEvidence',[])})
    return result

def main():
    from .registry import CONFIG
    from .member_history import extend
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,default=CONFIG);p.add_argument('--output',type=Path);a=p.parse_args()
    raw=[json.loads(f.read_text(encoding='utf8')) for f in sorted((a.config/'groups').glob('*.json'))]
    before=copy.deepcopy(raw)
    extend(before,a.config)
    result=apply(raw,a.config)
    extend(raw,a.config)
    mask_nonpublic(raw)
    print('SONAR_OWNER_COMPLETENESS='+json.dumps({'before':counts(before),'after':counts(raw),'application':result},ensure_ascii=False,separators=(',',':')))
    if a.output:
        report=name_reconciliation(raw,a.config)
        report['surnamePrivacyCandidates']=surname_privacy_candidates(raw)
        report['birthDateGaps']=birth_date_gaps(raw)
        report['rosterRecoveryQueue']=roster_recovery_queue(raw,a.config)
        print('SONAR_ROSTER_REVIEW_SUMMARY='+json.dumps({'groups':len(report['rosterRecoveryQueue']),'candidates':sum(len(r['candidates']) for r in report['rosterRecoveryQueue'])}))
        for row in report['rosterRecoveryQueue']:
            print('SONAR_ROSTER_REVIEW='+json.dumps({'groupId':row['groupId'],'candidates':row['candidates']},ensure_ascii=False,separators=(',',':')))
        for offset in range(0,len(report['birthDateGaps']),25):
            print('SONAR_BIRTH_DATE_GAPS='+json.dumps(report['birthDateGaps'][offset:offset+25],ensure_ascii=False,separators=(',',':')))
        print('SONAR_SURNAME_PRIVACY_CANDIDATES='+json.dumps(report['surnamePrivacyCandidates'],ensure_ascii=False,separators=(',',':')))
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        print('SONAR_NAME_RECONCILIATION='+json.dumps(report['summary'],ensure_ascii=False,separators=(',',':')))
if __name__=='__main__':main()
