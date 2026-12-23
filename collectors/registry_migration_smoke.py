"""Offline full-catalog migration smoke test; no production writes or network."""
import json,tempfile,time
from pathlib import Path
from datetime import datetime,timezone
from .registry_sqlite import connect,initialize,delta_since
from .collection_bootstrap import bootstrap

def main():
    start=time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'registry.sqlite'
        conn=connect(path)
        try:
            imported=initialize(conn,Path('config/groups'))
            result=bootstrap(conn,datetime.now(timezone.utc))
            counts={table:conn.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in ('registry_groups','registry_members','person_profiles','unified_persons','group_entities','unified_groups','activity_index','collection_schedule','collection_field_state')}
            expected=conn.execute('SELECT COUNT(DISTINCT person_id) FROM person_profiles').fetchone()[0]
            assert counts['unified_persons']==expected
            stats={'people':expected,'names':0,'activities':0,'linkedNames':0,'unresolvedNames':0,'conflictingProfiles':0}
            for pid,names,activities,verification in conn.execute('SELECT id,names,activities,verification FROM unified_persons'):
                ns=json.loads(names); acts=json.loads(activities)
                ids={n['id'] for n in ns}
                assert len(ids)==len(ns)
                assert len({a['id'] for a in acts})==len(acts)
                stats['names']+=len(ns)
                stats['activities']+=len(acts)
                stats['conflictingProfiles']+=bool(json.loads(verification).get('conflicts'))
                for a in acts:
                    if a['name_id'] is None:stats['unresolvedNames']+=1
                    else:
                        assert a['name_id'] in ids
                        stats['linkedNames']+=1
            assert counts['unified_groups']==counts['group_entities']
            assert not conn.execute('SELECT id FROM unified_groups EXCEPT SELECT group_id FROM group_entities').fetchall()
            assert not conn.execute('SELECT group_id FROM group_entities EXCEPT SELECT id FROM unified_groups').fetchall()
            for gid,profile in conn.execute('SELECT id,profile FROM unified_groups'):
                original=json.loads(conn.execute('SELECT payload FROM group_entities WHERE group_id=?',(gid,)).fetchone()[0])
                assert json.loads(profile)==original
            references={
                'missingPeople':conn.execute('SELECT COUNT(DISTINCT a.person_id) FROM activity_index a LEFT JOIN unified_persons p ON p.id=a.person_id WHERE p.id IS NULL').fetchone()[0],
                'missingGroups':conn.execute("SELECT COUNT(DISTINCT a.artist_id) FROM activity_index a LEFT JOIN unified_groups g ON g.id=a.artist_id WHERE a.kind='group' AND g.id IS NULL").fetchone()[0],
                'missingProjectPeople':conn.execute('SELECT COUNT(*) FROM project_participants p LEFT JOIN unified_persons u ON u.id=p.person_id WHERE u.id IS NULL').fetchone()[0],
                'missingProjectGroups':conn.execute('SELECT COUNT(*) FROM project_groups p LEFT JOIN unified_groups g ON g.id=p.group_id WHERE g.id IS NULL').fetchone()[0]
            }
            from .unified_registry import get_entity
            for (pid,) in conn.execute('SELECT id FROM unified_persons'):
                entity=get_entity(conn,'person',pid)
                assert entity['id']==pid
                expected_profiles=[{'owner_id':owner,'legacy_id':legacy,'profile':json.loads(payload)} for owner,legacy,payload in conn.execute('SELECT owner_id,legacy_id,payload FROM person_profiles WHERE person_id=? ORDER BY owner_id,legacy_id',(pid,))]
                assert entity['profile']['legacy_records']==expected_profiles
            member_overlap={'joinedRows':0,'exactRows':0,'exactPayloadBytes':0,'differentRows':0,'differentFields':{}}
            for projected,original in conn.execute('SELECT p.payload,m.payload FROM person_profiles p JOIN registry_members m ON p.legacy_id=m.id AND p.owner_id=m.group_id'):
                member_overlap['joinedRows']+=1
                left,right=json.loads(projected),json.loads(original)
                if left==right:
                    member_overlap['exactRows']+=1
                    member_overlap['exactPayloadBytes']+=len(projected.encode('utf-8'))
                else:
                    member_overlap['differentRows']+=1
                    for key in left.keys()|right.keys():
                        if key not in left or key not in right or left[key]!=right[key]:
                            fields=member_overlap['differentFields']
                            fields[key]=fields.get(key,0)+1


            for (gid,) in conn.execute('SELECT id FROM unified_groups'):
                assert get_entity(conn,'group',gid)['id']==gid
            from .registry_sqlite import get_group,fingerprint
            for gid,payload in conn.execute('SELECT id,payload FROM registry_groups'):
                assert payload=='{}'
                assert fingerprint(get_group(conn,gid))==fingerprint(json.loads((Path('config/groups')/(gid+'.json')).read_text(encoding='utf-8')))
            from .registry_roundtrip import verify_roundtrip,reconstruct_bundle
            for (gid,) in conn.execute('SELECT id FROM registry_groups'):
                assert reconstruct_bundle(conn,gid)==get_group(conn,gid)
            assert verify_roundtrip(conn)==imported
            integrity=conn.execute('PRAGMA integrity_check').fetchone()[0]
            assert integrity=='ok'
            assert initialize(conn,Path('config/groups'))==0
            from .registry import load_config
            legacy_config=load_config()
            sqlite_config=load_config(conn=conn)
            differences={}
            for key in legacy_config:
                left,right=legacy_config[key],sqlite_config[key]
                if left==right:continue
                if isinstance(left,list) and isinstance(right,list) and all(isinstance(x,dict) and 'id' in x for x in left+right):
                    lmap={x['id']:x for x in left}
                    rmap={x['id']:x for x in right}
                    fields={}
                    for eid in lmap.keys() & rmap.keys():
                        for field in lmap[eid].keys() | rmap[eid].keys():
                            if lmap[eid].get(field)!=rmap[eid].get(field):
                                fields[field]=fields.get(field,0)+1
                    differences[key]={'left':len(left),'right':len(right),'missing':len(lmap.keys()-rmap.keys()),'extra':len(rmap.keys()-lmap.keys()),'fields':fields,'orderEqual':[x['id'] for x in left]==[x['id'] for x in right]}
                else:
                    differences[key]={'type':type(left).__name__}
            assert not differences,differences
            assert not delta_since(conn)['events']
            from .unified_registry import edit_entity
            gid=conn.execute('SELECT id FROM unified_groups ORDER BY id LIMIT 1').fetchone()[0]
            source={'sourceUrl':'https://example.invalid/test','sourceType':'synthetic_test','checkedAt':'2026-12-23'}
            assert edit_entity(conn,'group',gid,'debutYear',1900,source)==1
            assert get_entity(conn,'group',gid)['profile']['debutYear']==1900
            assert edit_entity(conn,'group',gid,'debutYear',1900,source)==0
            assert len(delta_since(conn)['events'])==1
            # Exercise a real catalog identity linked to multiple legacy owners.
            row=conn.execute("SELECT p.person_id FROM person_profiles p JOIN person_kinds k ON k.owner_id=p.owner_id AND k.person_id=p.person_id WHERE k.kind='real' GROUP BY p.person_id HAVING COUNT(DISTINCT p.owner_id)>1 ORDER BY p.person_id LIMIT 1").fetchone()
            multi_owner_available=row is not None
            if row is None:
                row=conn.execute("SELECT person_id FROM person_profiles p JOIN person_kinds k USING(owner_id,person_id) WHERE k.kind='real' AND EXISTS (SELECT 1 FROM registry_members m WHERE m.id=p.legacy_id AND m.group_id=p.owner_id) ORDER BY person_id LIMIT 1").fetchone()
            assert row is not None
            pid=row[0]
            before=get_entity(conn,'person',pid)
            owners=before['profile']['legacy_records']
            assert len(owners)>=(2 if multi_owner_available else 1)
            changed=edit_entity(conn,'person',pid,'birthDate','1900-01-01',source)
            assert changed==len(owners)
            after=get_entity(conn,'person',pid)
            assert all(r['profile']['birthDate']=='1900-01-01' for r in after['profile']['legacy_records'])
            assert edit_entity(conn,'person',pid,'birthDate','1900-01-01',source)==0
            assert len(delta_since(conn)['events'])==1+changed
            from .registry_sqlite import replay_delta,get_group,fingerprint
            from .registry_sqlite import edit
            old_setting=get_group(conn,gid)['collectionEnabled']
            assert edit(conn,'group-settings',gid,'collectionEnabled',not old_setting,source)
            assert get_group(conn,gid)['collectionEnabled'] is (not old_setting)
            assert not edit(conn,'group-settings',gid,'collectionEnabled',not old_setting,source)
            try:
                edit(conn,'group-settings',gid,'collectionEnabled','false',source)
            except ValueError:pass
            else:raise AssertionError('Non-boolean setting accepted')
            assert len(delta_since(conn)['events'])==2+changed
            document=delta_since(conn)
            # A SQLite snapshot must be usable without importing any JSON files.
            import sqlite3
            snapshot_path=Path(tmp)/'standalone.sqlite'
            conn.commit()
            with sqlite3.connect(snapshot_path) as target:
                conn.backup(target)
            standalone=connect(snapshot_path)
            try:
                assert delta_since(standalone)==document
                assert {gid:fingerprint(get_group(standalone,gid)) for (gid,) in standalone.execute('SELECT id FROM registry_groups')}=={gid:fingerprint(get_group(conn,gid)) for (gid,) in conn.execute('SELECT id FROM registry_groups')}
                assert get_entity(standalone,'person',pid)==get_entity(conn,'person',pid)
                assert standalone.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            finally:standalone.close()
            replica=connect(Path(tmp)/'replica.sqlite')
            try:
                assert initialize(replica,Path('config/groups'))==imported
                assert replay_delta(replica,document)==len(document['events'])
                assert replay_delta(replica,document)==0
                assert delta_since(replica)==document
                assert {gid:fingerprint(get_group(replica,gid)) for (gid,) in replica.execute('SELECT id FROM registry_groups')}=={gid:fingerprint(get_group(conn,gid)) for (gid,) in conn.execute('SELECT id FROM registry_groups')}
                assert get_entity(replica,'person',pid)==get_entity(conn,'person',pid)
                assert replica.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            finally:replica.close()
            assert verify_roundtrip(conn)==imported
            from .registry_sqlite import canonical
            original_bytes=sum(len(canonical(get_group(conn,gid)).encode('utf-8')) for (gid,) in conn.execute('SELECT id FROM registry_groups'))
            # Recreate pre-compaction physical projections and reopen through migration.
            snapshots={table:conn.execute('SELECT * FROM '+table+' ORDER BY 1,2').fetchall() for table in ('person_profiles','group_entities','collection_schedule','collection_field_state')}
            bundle_hashes={gid:fingerprint(get_group(conn,gid)) for (gid,) in conn.execute('SELECT id FROM registry_groups')}
            previous_delta=delta_since(conn)
            with conn:
                for gid in bundle_hashes:
                    conn.execute('UPDATE registry_groups SET payload=? WHERE id=?',(canonical(get_group(conn,gid)),gid))
                for table in ('person_profiles','group_entities'):
                    conn.execute('CREATE TABLE legacy_'+table+' AS SELECT * FROM '+table)
                    conn.execute('DROP VIEW '+table)
                    conn.execute('ALTER TABLE legacy_'+table+' RENAME TO '+table)
                conn.execute('DELETE FROM activity_index_version')
                conn.execute('INSERT INTO activity_index_version VALUES (8)')
            conn.close()
            conn=connect(path)
            for table,rows in snapshots.items():
                actual=conn.execute('SELECT * FROM '+table+' ORDER BY 1,2').fetchall()
                if table in ('person_profiles','group_entities'):
                    def decoded(records):
                        return {tuple(row[:-1]):json.loads(row[-1]) for row in records}
                    assert len(actual)==len(rows) and decoded(actual)==decoded(rows),table
                else:
                    assert sorted(actual,key=repr)==sorted(rows,key=repr),table
            assert bundle_hashes=={gid:fingerprint(get_group(conn,gid)) for (gid,) in conn.execute('SELECT id FROM registry_groups')}
            assert previous_delta==delta_since(conn)
            assert not conn.execute("SELECT id FROM registry_groups WHERE payload!='{}'").fetchall()
            assert conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            header_bytes=conn.execute('SELECT SUM(length(CAST(metadata AS BLOB))+length(CAST(member_order AS BLOB))) FROM registry_bundle_headers').fetchone()[0]
            before_bytes=path.stat().st_size
            page_size=conn.execute('PRAGMA page_size').fetchone()[0]
            free_pages=conn.execute('PRAGMA freelist_count').fetchone()[0]
            hashes={gid:fingerprint(get_group(conn,gid)) for (gid,) in conn.execute('SELECT id FROM registry_groups')}
            delta_before=delta_since(conn)
            conn.commit()
            conn.execute('VACUUM')
            after_bytes=path.stat().st_size
            assert conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not conn.execute('PRAGMA foreign_key_check').fetchall()
            assert hashes=={gid:fingerprint(get_group(conn,gid)) for (gid,) in conn.execute('SELECT id FROM registry_groups')}
            assert delta_before==delta_since(conn)
            vacuum={'beforeBytes':before_bytes,'afterBytes':after_bytes,'savedBytes':before_bytes-after_bytes,'freeBytesBefore':page_size*free_pages,'savedPercent':round(100*(before_bytes-after_bytes)/before_bytes,2)}
            storage={}
            for name,bytes in conn.execute("SELECT name,SUM(pgsize) FROM dbstat GROUP BY name ORDER BY SUM(pgsize) DESC"):
                storage[name]=bytes
            assert sum(storage.values())<=after_bytes
            report={'standaloneSnapshot':'ok','deltaReplay':'ok','personEdit':{'multiOwnerAvailable':multi_owner_available,'owners':len(owners),'changed':changed},'legacyUpgrade':'ok','memberOverlap':member_overlap,'storageBytesByObject':storage,'vacuum':vacuum,'roundtripBundles':imported,'originalBundleBytes':original_bytes,'splitHeaderBytes':header_bytes,'imported':imported,'counts':counts,'unified':stats,'references':references,'bootstrap':result,'integrity':integrity,'sqliteBytes':path.stat().st_size,'elapsedSeconds':round(time.monotonic()-start,3),'mode':'offline_temporary'}
            print('SONAR_MIGRATION_SMOKE='+json.dumps(report,ensure_ascii=False))
            Path('reports/registry-migration-smoke.json').write_text(json.dumps(report,indent=2),encoding='utf8')
        finally:conn.close()

if __name__=='__main__':main()
