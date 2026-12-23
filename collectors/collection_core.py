"""Shared SQLite cache and collection lifecycle policy."""
import json
import hashlib
from datetime import timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_outcomes (
 source_id TEXT NOT NULL, field TEXT NOT NULL, claim_id TEXT NOT NULL,
 correct INTEGER NOT NULL CHECK(correct IN (0,1)), reference TEXT NOT NULL,
 observed_at TEXT NOT NULL, PRIMARY KEY(source_id,field,claim_id)
);
CREATE TABLE IF NOT EXISTS verification_evidence (
 entity_id TEXT NOT NULL, field TEXT NOT NULL, source_url TEXT NOT NULL,
 independence_key TEXT NOT NULL, source_kind TEXT NOT NULL, value TEXT NOT NULL,
 observed_at TEXT NOT NULL, PRIMARY KEY(entity_id,field,source_url)
);
CREATE INDEX IF NOT EXISTS verification_entity_field ON verification_evidence(entity_id,field);
CREATE TABLE IF NOT EXISTS collection_cache (
 namespace TEXT NOT NULL, cache_key TEXT NOT NULL, payload TEXT NOT NULL,
 digest TEXT NOT NULL, expires_at TEXT NOT NULL, PRIMARY KEY(namespace,cache_key)
);
CREATE TABLE IF NOT EXISTS collection_schedule (
 entity_id TEXT PRIMARY KEY, state TEXT NOT NULL, next_check_at TEXT, interval_days INTEGER
);
CREATE INDEX IF NOT EXISTS collection_due ON collection_schedule(next_check_at);
CREATE TABLE IF NOT EXISTS collection_field_state (entity_id TEXT NOT NULL, field TEXT NOT NULL, status TEXT NOT NULL, checked_at TEXT NOT NULL, PRIMARY KEY(entity_id,field));
CREATE TABLE IF NOT EXISTS collection_priority (entity_id TEXT PRIMARY KEY, priority INTEGER NOT NULL, reason TEXT NOT NULL, requested_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS collection_priority_rank ON collection_priority(priority,requested_at);
CREATE TABLE IF NOT EXISTS collection_budget (provider TEXT PRIMARY KEY, daily_limit INTEGER NOT NULL CHECK(daily_limit>=0), timezone_name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS collection_usage (provider TEXT NOT NULL, day TEXT NOT NULL, used INTEGER NOT NULL CHECK(used>=0), PRIMARY KEY(provider,day));
CREATE TABLE IF NOT EXISTS collection_feedback (entity_id TEXT PRIMARY KEY, unchanged_count INTEGER NOT NULL, failure_count INTEGER NOT NULL, last_success_at TEXT, last_result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lifecycle_watch (entity_id TEXT PRIMARY KEY, next_review_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lifecycle_watch_due ON lifecycle_watch(next_review_at);
CREATE TABLE IF NOT EXISTS lifecycle_events (entity_id TEXT NOT NULL, event_key TEXT NOT NULL, event_type TEXT NOT NULL, evidence_url TEXT NOT NULL, observed_at TEXT NOT NULL, previous_state TEXT NOT NULL, next_state TEXT NOT NULL, PRIMARY KEY(entity_id,event_key));
"""
def source_key(url):
    p=urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:
        raise ValueError('Invalid source URL')
    return urlunsplit((p.scheme,p.netloc.lower(),p.path or '/',p.query,''))

def stamp(now):
    if now.tzinfo is None:
        raise ValueError('Timezone required')
    return now.astimezone(timezone.utc).isoformat(timespec='microseconds')

def put(conn, namespace, key, value, now, days):
    if days <= 0:
        raise ValueError('Positive TTL required')
    payload=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    digest=hashlib.sha256(payload.encode()).hexdigest()
    conn.execute("""INSERT INTO collection_cache VALUES (?,?,?,?,?)
      ON CONFLICT(namespace,cache_key) DO UPDATE SET payload=excluded.payload,
      digest=excluded.digest,expires_at=excluded.expires_at""",
      (namespace,key,payload,digest,stamp(now+timedelta(days=days))))
    return digest

def get(conn, namespace, key, now):
    row=conn.execute("SELECT payload,digest FROM collection_cache WHERE namespace=? AND cache_key=? AND expires_at>?",
      (namespace,key,stamp(now))).fetchone()
    return (json.loads(row[0]),row[1]) if row else None

INTERVALS={'active':30,'new':7,'changed':7,'unknown':30,'inactive':60,'hiatus':90,
 'retired':None,'dormant':180,'deceased':None,'disbanded':None,'project_ended':None}

WATCH_STATES={'disbanded','project_ended','retired'}

def schedule(conn, entity_id, state, now):
    previous=conn.execute('SELECT state FROM collection_schedule WHERE entity_id=?',(entity_id,)).fetchone()
    if previous and previous[0]=='deceased' and state!='deceased':raise ValueError('Deceased entity cannot be reactivated')
    days=INTERVALS[state]
    due=stamp(now+timedelta(days=days)) if days is not None else None
    conn.execute("""INSERT INTO collection_schedule VALUES (?,?,?,?)
      ON CONFLICT(entity_id) DO UPDATE SET state=excluded.state,
      next_check_at=excluded.next_check_at,interval_days=excluded.interval_days""",
      (entity_id,state,due,days))
    if days is None:
        conn.execute('DELETE FROM collection_priority WHERE entity_id=?',(entity_id,))
    if state in WATCH_STATES:
        conn.execute('INSERT OR IGNORE INTO lifecycle_watch VALUES (?,?)',(entity_id,stamp(now+timedelta(days=365))))
    else:
        conn.execute('DELETE FROM lifecycle_watch WHERE entity_id=?',(entity_id,))

def due_entities(conn, now, limit=100):
    return [r[0] for r in conn.execute("SELECT entity_id FROM collection_schedule WHERE next_check_at<=? ORDER BY next_check_at,entity_id LIMIT ?",(stamp(now),limit))]


class CachedSource:
    """Per-process singleflight with persistent cache; loader errors are not cached."""
    def __init__(self, path):
        import sqlite3
        from threading import Lock
        self.conn=sqlite3.connect(path,check_same_thread=False)
        self.conn.executescript(SCHEMA)
        self.lock=Lock()
        self.keys={}
    def fetch(self, namespace, url, loader, days=7, provider=None, cost=1):
        from datetime import datetime
        from threading import Lock
        key=source_key(url)
        with self.lock:
            gate=self.keys.setdefault((namespace,key),Lock())
        with gate:
            now=datetime.now(timezone.utc)
            with self.lock:
                hit=get(self.conn,namespace,key,now)
            if hit is not None:return hit[0]
            if provider is not None:
                with self.lock:reserve_budget(self.conn,provider,now,cost)
            value=loader(url)
            with self.lock, self.conn:
                put(self.conn,namespace,key,value,now,days)
            return value
    def close(self):
        self.conn.close()


def annual_review_due(conn,now,limit=100):
    return [r[0] for r in conn.execute('SELECT entity_id FROM lifecycle_watch WHERE next_review_at<=? ORDER BY next_review_at,entity_id LIMIT ?',(stamp(now),limit))]

def complete_annual_review(conn,entity_id,now):
    conn.execute('UPDATE lifecycle_watch SET next_review_at=? WHERE entity_id=?',(stamp(now+timedelta(days=365)),entity_id))

def observe_activity(conn,entity_id,event_key,event_type,evidence_url,now,verified=False):
    """Only verified sustained restart events reactivate a monitored entity."""
    row=conn.execute('SELECT state FROM collection_schedule WHERE entity_id=?',(entity_id,)).fetchone()
    if not row:raise ValueError('Unknown entity')
    if row[0]=='deceased' or not verified:return False
    if not event_key.strip():raise ValueError('Event key required')
    url=source_key(evidence_url)
    if not url.startswith('https://'):raise ValueError('HTTPS evidence required')
    if conn.execute('SELECT 1 FROM lifecycle_events WHERE entity_id=? AND event_key=?',(entity_id,event_key)).fetchone():return False
    state=row[0]
    restart=event_type in {'official_reunion','confirmed_sustained_restart'} and state in WATCH_STATES|{'hiatus','inactive','dormant'}
    with conn:
        conn.execute('INSERT INTO lifecycle_events VALUES (?,?,?,?,?,?,?)',(entity_id,event_key,event_type,url,stamp(now),state,'active' if restart else state))
        if restart:schedule(conn,entity_id,'active',now)
    return restart


# Initial policy bounds; calibrate against observed change and failure rates.
ADAPTIVE_BOUNDS={'active':(7,90),'new':(3,30),'changed':(3,30),'unknown':(7,90),
                 'inactive':(30,180),'hiatus':(30,365),'dormant':(90,365)}

def record_collection_result(conn,entity_id,result,now):
    """Adjust only a scheduled entity; failures never count as unchanged."""
    if result not in ('changed','unchanged','failed'):raise ValueError('Unknown collection result')
    row=conn.execute('SELECT state,interval_days FROM collection_schedule WHERE entity_id=?',(entity_id,)).fetchone()
    if not row:raise ValueError('Unknown entity')
    state,interval=row
    if state not in ADAPTIVE_BOUNDS:return None
    low,high=ADAPTIVE_BOUNDS[state]
    previous=conn.execute('SELECT unchanged_count,failure_count,last_success_at FROM collection_feedback WHERE entity_id=?',(entity_id,)).fetchone()
    unchanged,failures,last_success=previous or (0,0,None)
    if result=='failed':
        failures+=1
        delay=min(24,2**min(failures-1,5))
        due=now+timedelta(hours=delay)
    else:
        failures=0
        last_success=stamp(now)
        unchanged=unchanged+1 if result=='unchanged' else 0
        interval=min(high,max(low,(interval*3+1)//2)) if result=='unchanged' else low
        # Stable per-entity jitter, without changing nominal interval.
        fraction=int(hashlib.sha256((entity_id+stamp(now)).encode()).hexdigest()[:8],16)/0xffffffff
        due=now+timedelta(days=max(low,min(high,interval*(0.9+0.2*fraction))))
    with conn:
        conn.execute('INSERT INTO collection_feedback VALUES (?,?,?,?,?) ON CONFLICT(entity_id) DO UPDATE SET unchanged_count=excluded.unchanged_count,failure_count=excluded.failure_count,last_success_at=excluded.last_success_at,last_result=excluded.last_result',(entity_id,unchanged,failures,last_success,result))
        conn.execute('UPDATE collection_schedule SET next_check_at=?,interval_days=? WHERE entity_id=?',(stamp(due),interval,entity_id))
    return {'intervalDays':interval,'nextCheckAt':stamp(due),'unchangedCount':unchanged,'failureCount':failures}


STABLE_FIELDS=frozenset({'legalNames','birthDate','gender','debutDate'})
DYNAMIC_FIELDS=frozenset({'stageName','agencyHistory','membershipHistory','activityStatus'})
FIELD_STATUSES=frozenset({'verified','unconfirmed','private','not_applicable','stale'})

def set_field_state(conn,entity_id,field,status,now):
    if field not in STABLE_FIELDS|DYNAMIC_FIELDS or status not in FIELD_STATUSES:
        raise ValueError('Unknown field or status')
    conn.execute('INSERT INTO collection_field_state VALUES (?,?,?,?) ON CONFLICT(entity_id,field) DO UPDATE SET status=excluded.status,checked_at=excluded.checked_at',(entity_id,field,status,stamp(now)))

def fields_to_collect(conn,entity_id,fields,correction_fields=()):
    """Return only eligible fields; explicit correction evidence can reopen stable fields."""
    requested=set(fields)
    corrections=set(correction_fields)
    if not requested<=STABLE_FIELDS|DYNAMIC_FIELDS or not corrections<=requested:
        raise ValueError('Unknown requested field or correction')
    row=conn.execute('SELECT state FROM collection_schedule WHERE entity_id=?',(entity_id,)).fetchone()
    if row and row[0] in WATCH_STATES|{'deceased'}:return []
    states=dict(conn.execute('SELECT field,status FROM collection_field_state WHERE entity_id=?',(entity_id,)))
    return sorted(f for f in requested if states.get(f)!='not_applicable' and (f in corrections or (states.get(f)!='private' and (f in DYNAMIC_FIELDS or states.get(f)!='verified'))))


PRIORITY={'new':80,'changed':80,'correction':70,'missing':50,'routine':20,'annual':10}

def request_collection(conn,entity_id,reason,now):
    if reason not in PRIORITY:raise ValueError('Unknown priority reason')
    row=conn.execute('SELECT state FROM collection_schedule WHERE entity_id=?',(entity_id,)).fetchone()
    if not row or row[0] in WATCH_STATES|{'deceased'}:return False
    conn.execute('INSERT INTO collection_priority VALUES (?,?,?,?) ON CONFLICT(entity_id) DO UPDATE SET priority=excluded.priority,reason=excluded.reason,requested_at=excluded.requested_at WHERE excluded.priority>=collection_priority.priority',(entity_id,PRIORITY[reason],reason,stamp(now)))
    return True

def prioritized_due(conn,now,limit=100):
    if not 1<=limit<=10000:raise ValueError('Invalid limit')
    current=stamp(now)
    return [dict(entityId=r[0],reason=r[1],score=r[2],requestedAt=r[3]) for r in conn.execute("""
      SELECT s.entity_id,COALESCE(p.reason,'routine'),
        COALESCE(p.priority,20)+MAX(0,julianday(?)-julianday(CASE WHEN p.entity_id IS NOT NULL THEN p.requested_at ELSE s.next_check_at END))*2 AS score,p.requested_at
      FROM collection_schedule s LEFT JOIN collection_priority p ON p.entity_id=s.entity_id
      WHERE s.next_check_at IS NOT NULL AND (s.next_check_at<=? OR p.requested_at<=?)
      ORDER BY score DESC,s.entity_id LIMIT ?
      """,(current,current,current,limit))]

def acknowledge_priority(conn,entity_id,requested_at):
    """Do not remove a newer request after processing an older one."""
    return conn.execute('DELETE FROM collection_priority WHERE entity_id=? AND requested_at=?',(entity_id,requested_at)).rowcount==1


class BudgetExceeded(RuntimeError):
    pass

def configure_budget(conn,provider,daily_limit,timezone_name='UTC'):
    from zoneinfo import ZoneInfo
    ZoneInfo(timezone_name)
    if not provider.strip() or not isinstance(daily_limit,int) or daily_limit<0:
        raise ValueError('Invalid provider budget')
    conn.execute('INSERT INTO collection_budget VALUES (?,?,?) ON CONFLICT(provider) DO UPDATE SET daily_limit=excluded.daily_limit,timezone_name=excluded.timezone_name',(provider,daily_limit,timezone_name))

def reserve_budget(conn,provider,now,cost=1):
    """Atomically reserve quota units before an external request. Fail closed if unconfigured."""
    from zoneinfo import ZoneInfo
    stamp(now)
    if not isinstance(cost,int) or cost<=0:raise ValueError('Positive integer cost required')
    if conn.in_transaction:raise ValueError('Budget reservation requires a dedicated transaction')
    conn.execute('BEGIN IMMEDIATE')
    try:
        row=conn.execute('SELECT daily_limit,timezone_name FROM collection_budget WHERE provider=?',(provider,)).fetchone()
        if row is None:raise BudgetExceeded('Provider budget not configured')
        limit,tz=row
        day=now.astimezone(ZoneInfo(tz)).date().isoformat()
        used=conn.execute('SELECT used FROM collection_usage WHERE provider=? AND day=?',(provider,day)).fetchone()
        total=(used[0] if used else 0)+cost
        if total>limit:raise BudgetExceeded('Daily provider budget exhausted')
        conn.execute('INSERT INTO collection_usage VALUES (?,?,?) ON CONFLICT(provider,day) DO UPDATE SET used=excluded.used',(provider,day,total))
        conn.commit()
        return {'provider':provider,'day':day,'used':total,'remaining':limit-total}
    except BaseException:
        conn.rollback()
        raise
