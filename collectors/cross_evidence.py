"""Conservative evidence aggregation; decisions are recommendations, not registry writes."""
import json
from urllib.parse import urlsplit
from .collection_core import source_key,stamp


def add_evidence(conn,entity_id,field,value,url,now,source_kind='secondary',independence_key=None):
    url=source_key(url)
    if not url.startswith('https://') or value is None or value=='':
        raise ValueError('Nonempty evidence and HTTPS required')
    if source_kind not in {'official','press','secondary','namuwiki'}:raise ValueError('Unknown source kind')
    host=urlsplit(url).hostname.removeprefix('www.')
    key=independence_key or host
    if not key.strip():raise ValueError('Independence key required')
    conn.execute("""INSERT INTO verification_evidence VALUES (?,?,?,?,?,?,?)
      ON CONFLICT(entity_id,field,source_url) DO UPDATE SET
      independence_key=excluded.independence_key,source_kind=excluded.source_kind,
      value=excluded.value,observed_at=excluded.observed_at
      WHERE excluded.observed_at>=verification_evidence.observed_at""",
      (entity_id,field,url,key,source_kind,json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')),stamp(now)))

def evaluate(conn,entity_id,field):
    rows=conn.execute('SELECT source_url,independence_key,source_kind,value FROM verification_evidence WHERE entity_id=? AND field=? ORDER BY source_url',(entity_id,field)).fetchall()
    values={r[3] for r in rows}
    independent={r[1] for r in rows}
    hosts={urlsplit(r[0]).hostname.removeprefix('www.') for r in rows}
    # Require both distinct publisher hosts and distinct provenance keys.
    # A distinct host and provenance pair must exist; do not count mirrors twice.
    edges={(urlsplit(r[0]).hostname.removeprefix('www.'),r[1]) for r in rows}
    count=2 if any(h!=h2 and k!=k2 for h,k in edges for h2,k2 in edges) else int(bool(edges))
    status='conflict' if len(values)>1 else 'corroborated_candidate' if count>=2 else 'insufficient_evidence'
    return {'entityId':entity_id,'field':field,'status':status,'independentThresholdCount':count,
            'values':[json.loads(v) for v in sorted(values)],'sources':[r[0] for r in rows]}
