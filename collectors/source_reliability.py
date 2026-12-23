"""Adaptive reliability from independently adjudicated claims, not source agreement."""
from .collection_core import stamp

PRIORS={'official':95,'release':90,'press':80,'wikipedia':65,'namuwiki':70,
        'karchives':55,'kprofiles':45,'dbkpop':40,'unknown':50}
PRIOR_WEIGHT=20

def record_outcome(conn,source_id,field,claim_id,correct,reference,now):
    """claim_id must identify the original claim, not a repeated fetch.
    Caller must independently adjudicate the claim before invoking this function.
    """
    if type(correct) is not bool or not all(isinstance(x,str) and x.strip() for x in (source_id,field,claim_id,reference)):
        raise ValueError('Explicit adjudication required')
    conn.execute("""INSERT INTO source_outcomes VALUES (?,?,?,?,?,?)
      ON CONFLICT(source_id,field,claim_id) DO UPDATE SET
      correct=excluded.correct,reference=excluded.reference,observed_at=excluded.observed_at
      WHERE excluded.observed_at>source_outcomes.observed_at""",
      (source_id,field,claim_id,int(correct),reference,stamp(now)))

def reliability(conn,source_id,field=None,source_kind='unknown'):
    prior=PRIORS[source_kind]/100
    sql='SELECT COUNT(*),COALESCE(SUM(correct),0) FROM source_outcomes WHERE source_id=?'
    params=(source_id,)
    if field is not None:
        sql+=' AND field=?';params+=(field,)
    n,s=conn.execute(sql,params).fetchone()
    return {'score':round(100*(prior*PRIOR_WEIGHT+s)/(PRIOR_WEIGHT+n),2),
            'evaluated':n,'correct':s,'incorrect':n-s}

def rank_sources(conn,field,sources):
    """Rank configured providers, preserving all candidates for independent checks."""
    ranked=[]
    for source in sources:
        result=reliability(conn,source['id'],field,source['kind'])
        ranked.append({**source,**result})
    return sorted(ranked,key=lambda s:(-s['score'],s['id']))
