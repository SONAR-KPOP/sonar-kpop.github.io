"""Opt-in bounded real-provider trial on temporary catalog; never publishes."""
import os,json,tempfile
from pathlib import Path
from datetime import datetime,timezone
from .registry_sqlite import connect,initialize
from .collection_bootstrap import bootstrap
from .collection_core import configure_budget,request_collection
from .namuwiki import NamuwikiClient
from .namuwiki_adapter import adapter
from .engine_cycle import run_cycle

def main():
    key=os.environ.get('NAMUWIKI_API_KEY')
    if not key:
        print('SONAR_LIVE_TRIAL='+json.dumps({'status':'blocked_missing_secret'}))
        return
    with tempfile.TemporaryDirectory() as tmp:
        conn=connect(Path(tmp)/'trial.sqlite')
        try:
            initialize(conn,Path('config/groups'))
            now=datetime.now(timezone.utc)
            bootstrap(conn,now)
            with conn:
                configure_budget(conn,'namuwiki',3)
                for (eid,) in conn.execute("""SELECT g.group_id FROM group_entities g JOIN collection_schedule s ON s.entity_id=g.group_id WHERE s.next_check_at IS NOT NULL AND json_extract(g.payload,'$.debutDate') IS NULL ORDER BY g.group_id LIMIT 3"""):
                    request_collection(conn,eid,'missing',now)
            client=NamuwikiClient(key,cache=conn,provider='namuwiki')
            providers=[{'id':'namuwiki','kind':'namuwiki','fields':{'debutDate','agencyHistory'},'collect':adapter(conn,client)}]
            result=run_cycle(conn,providers,now,limit=3)
            result['requests']=conn.execute('SELECT COALESCE(SUM(used),0) FROM collection_usage').fetchone()[0]
            result['status']='trial_completed'
            print('SONAR_LIVE_TRIAL='+json.dumps(result,ensure_ascii=False))
        finally:conn.close()

if __name__=='__main__':main()
