"""Validate cross-domain references without cross-database SQL joins."""
import sqlite3
from contextlib import closing
from .domain_ids import require

ARTISTS={'person','group','virtual_person','virtual_group'}
REFERENCES={
 'project': [('project_groups','group_id','artist',{'group','virtual_group'}),
             ('project_participants','person_id','artist',{'person','virtual_person'})],
 'music': [('credits','artist_id','artist',ARTISTS)],
 'youtube': [('channel_artists','artist_id','artist',ARTISTS),
             ('video_artists','artist_id','artist',ARTISTS),
             ('video_projects','project_id','project',{'project'}),
             ('video_music','recording_id','music',{'recording'}),
             ('activity_daily','artist_id','artist',ARTISTS),
             ('activity_monthly','artist_id','artist',ARTISTS)]
}

def validate_reference(system,entity_id,domain,kinds):
    row=require(system,entity_id,domain)
    if row[1] not in kinds:
        raise ValueError('Incompatible reference kind: '+entity_id)
    return row

def audit(paths):
    """Read-only audit; unresolved references are reported, never auto-created."""
    issues=[]
    checked=0
    with closing(sqlite3.connect(paths['system'].resolve().as_uri()+'?mode=ro',uri=True)) as system:
        system.execute('BEGIN')
        for domain,rules in REFERENCES.items():
            with closing(sqlite3.connect(paths[domain].resolve().as_uri()+'?mode=ro',uri=True)) as conn:
                conn.execute('BEGIN')
                for table,column,target,kinds in rules:
                    for (entity_id,) in conn.execute('SELECT DISTINCT '+column+' FROM '+table):
                        checked+=1
                        try:
                            validate_reference(system,entity_id,target,kinds)
                        except ValueError as exc:
                            issues.append({'domain':domain,'table':table,'column':column,'id':entity_id,'error':str(exc)})
                for row in conn.execute('PRAGMA foreign_key_check'):
                    issues.append({'domain':domain,'foreignKey':list(row)})
    return {'checked':checked,'issues':issues,'ok':not issues}
