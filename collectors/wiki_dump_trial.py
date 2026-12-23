"""Bounded local dump trial using existing collection adapter."""
import argparse,json,tempfile
from pathlib import Path
from datetime import datetime,timezone
from .wiki_dump import DumpClient
from .registry_sqlite import connect,initialize,delta_since
from .collection_bootstrap import bootstrap
from .namuwiki_adapter import adapter

def main():
    parser=argparse.ArgumentParser()
    for name in ('path','table','title_column','text_column'):parser.add_argument(name)
    parser.add_argument('--codec',choices=('text','utf8','gzip','zlib'),default='text')
    parser.add_argument('--limit',type=int,default=10)
    args=parser.parse_args()
    if not 1<=args.limit<=100:parser.error('limit must be 1..100')
    import gzip,zlib
    decoders={'text':None,'utf8':lambda b:b.decode('utf8'),'gzip':lambda b:gzip.decompress(b).decode('utf8'),'zlib':lambda b:zlib.decompress(b).decode('utf8')}
    client=DumpClient(args.path,args.table,args.title_column,args.text_column,decoders[args.codec])
    try:
        with tempfile.TemporaryDirectory() as tmp:
            conn=connect(Path(tmp)/'trial.sqlite')
            try:
                initialize(conn,Path('config/groups'))
                bootstrap(conn,datetime.now(timezone.utc))
                collect=adapter(conn,client)
                ids=[r[0] for r in conn.execute("""SELECT g.group_id FROM group_entities g JOIN collection_schedule s ON s.entity_id=g.group_id WHERE s.next_check_at IS NOT NULL AND COALESCE(json_extract(g.payload,'$.debutDate'),'')='' ORDER BY g.group_id LIMIT ?""",(args.limit,))]
                for eid in ids:collect(eid,{'debutDate','agencyHistory'})
                rows=[json.loads(r[0]) for r in conn.execute("SELECT payload FROM collection_cache WHERE namespace='namuwiki-candidates-v1'")]
                assert not delta_since(conn)['events']
                print(json.dumps({'attempted':len(ids),'found':sum(r['found'] for r in rows),'withCandidates':sum(bool(r['candidates']) for r in rows),'canonicalWrites':False},ensure_ascii=False))
            finally:conn.close()
    finally:client.close()

if __name__=='__main__':main()
