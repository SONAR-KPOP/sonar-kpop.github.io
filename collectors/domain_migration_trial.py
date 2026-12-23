"""Measure existing checkout migration without modifying public data."""
import json
import tempfile
import sqlite3
from pathlib import Path
from contextlib import closing
from .domain_databases import bootstrap
from .youtube_migration import migrate as youtube
from .music_migration import migrate as music
def main():
    with tempfile.TemporaryDirectory() as tmp:
        paths=bootstrap(tmp)
        data=Path('public/data')
        report={}
        from .registry_sqlite import connect, initialize
        from .domain_databases import migrate_metadata
        legacy=Path(tmp)/'legacy.sqlite'
        with closing(connect(legacy)) as conn:
            report['artistImported']=initialize(conn,Path('config/groups'))
            with closing(sqlite3.connect(paths['artist'])) as target:
                conn.backup(target)
        split=Path(tmp)/'metadata'
        report['metadata']=migrate_metadata(legacy,split)
        paths['project']=split/'project.sqlite'
        paths['system']=split/'system.sqlite'
        if (data/'catalog.json').is_file():
            report['youtube']=youtube(data,paths['youtube'])
        else:report['youtube']='missing_catalog'
        seed=Path('config/music-credits.json')
        if seed.is_file():
            ids={json.loads(p.read_text(encoding='utf-8-sig'))['id'] for p in Path('config/groups').glob('*.json')}
            with closing(sqlite3.connect(paths['music'])) as conn:
                report['music']=music(conn,json.loads(seed.read_text(encoding='utf-8-sig')),ids)
        else:report['music']='missing_seed'
        report['bytes']={k:p.stat().st_size for k,p in paths.items()}
        print('SONAR_DOMAIN_TRIAL='+json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
