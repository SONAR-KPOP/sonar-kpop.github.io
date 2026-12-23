"""Project canonical member profile fields into existing solo catalog records."""
from copy import deepcopy

def inherit_solo_profiles(bundles):
    members = {m['id']: m for g in bundles for m in g.get('members', [])}
    for g in bundles:
        if g.get('artistType') != 'solo':
            continue
        ids = set(g.get('relatedMemberIds') or [])
        mid = g.get('reviewedMemberId') or (next(iter(ids)) if len(ids) == 1 else None)
        m = members.get(mid)
        if not m:
            continue
        p = g.setdefault('personProfile', {})
        a, b = p.get('birthDate'), m.get('birthDate')
        if a and b and not (a.startswith(b) or b.startswith(a)):
            continue
        def inherit(key):
            if p.get(key) or p.get('profileSources', {}).get(key, {}).get('locked'):
                return
            value = m.get(key)
            src = m.get('profileSources', {}).get(key, {})
            if not value or not src.get('sourceUrl'):
                return
            p[key] = deepcopy(value)
            p.setdefault('profileSources', {})[key] = {**deepcopy(src), 'inheritedFromMemberId': mid}
        if p.get('legalNameStatus') not in ('private', 'not_applicable') and m.get('legalNameStatus') not in ('private', 'not_applicable'):
            inherit('legalNames')
            if p.get('legalNames') and p.get('profileSources', {}).get('legalNames', {}).get('inheritedFromMemberId') == mid:
                if not p.get('legalNameStatus') and m.get('legalNameStatus'):
                    p['legalNameStatus'] = m['legalNameStatus']
        if p.get('birthDateStatus') not in ('private', 'not_applicable') and m.get('birthDateStatus') not in ('private', 'not_applicable'):
            inherit('birthDate')
            if p.get('birthDate') == b:
                inherit('birthDatePrecision')

def audit(catalog):
    rows = []
    for g in catalog['groups']:
        if g.get('artistType') != 'solo':
            continue
        p = g.get('personProfile') or {}
        name_ok = bool(p.get('legalNames') or p.get('legalNameHistory')) or p.get('legalNameStatus') in ('private', 'not_applicable')
        date_ok = len(p.get('birthDate') or '') == 10 or p.get('birthDateStatus') in ('private', 'not_applicable')
        rows.append({'id':g['id'], 'stage':g['name'], 'nameResolved':name_ok, 'birthDateResolved':date_ok, 'birthDate':p.get('birthDate'), 'legalNames':p.get('legalNames'), 'relatedMemberIds':g.get('relatedMemberIds',[]), 'inheritedFields':[k for k,v in p.get('profileSources',{}).items() if isinstance(v,dict) and v.get('inheritedFromMemberId')]})
    return {'total':len(rows), 'nameResolved':sum(r['nameResolved'] for r in rows), 'birthDateResolved':sum(r['birthDateResolved'] for r in rows), 'inheritedProfiles':sum(bool(r['inheritedFields']) for r in rows), 'remaining':[r for r in rows if not (r['nameResolved'] and r['birthDateResolved'])]}

if __name__ == '__main__':
    import json
    from .registry import load_config
    print('SONAR_SOLO_COMPLETENESS='+json.dumps(audit(load_config()),ensure_ascii=False))
