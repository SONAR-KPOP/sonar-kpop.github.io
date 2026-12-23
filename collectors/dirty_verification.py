"""Incremental structural checks; publication still requires full catalog validation."""
from .dirty_queue import pending, acknowledge
from .activity_index import person_profiles, group_entity, activities, group_people

def check_entity(conn,kind,entity_id):
    errors=[]
    if kind=='person':
        profiles=person_profiles(conn,entity_id)
        if not profiles:errors.append('missing_person_profile')
        dates={r['profile'].get('birthDate') for r in profiles if r['profile'].get('birthDate')}
        if any(not (a.startswith(b) or b.startswith(a)) for a in dates for b in dates):
            errors.append('conflicting_birth_dates')
        for aid,activity_kind,status in activities(conn,entity_id):
            if activity_kind=='group' and group_entity(conn,aid) is None:
                errors.append('missing_group:'+aid)
    elif kind=='group':
        if group_entity(conn,entity_id) is None:errors.append('missing_group')
        for pid,status in group_people(conn,entity_id):
            if not person_profiles(conn,pid):errors.append('missing_person:'+pid)
    else:errors.append('unsupported_kind')
    return sorted(set(errors))

def process(conn,limit=100):
    if not 1<=limit<=10000:raise ValueError('Invalid batch limit')
    results=[]
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        for kind,eid,revision in pending(conn,limit):
            errors=check_entity(conn,kind,eid)
            cleared=not errors and acknowledge(conn,kind,eid,revision)
            results.append({'kind':kind,'id':eid,'revision':revision,'errors':errors,'cleared':cleared})
    return {'checked':len(results),'cleared':sum(r['cleared'] for r in results),'results':results}
