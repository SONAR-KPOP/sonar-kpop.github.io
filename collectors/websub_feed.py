"""Receiver integration: build a public overlay from already authenticated events.

Call from a durable, single-writer receiver worker, using its shared API budget.
No HTTP webhook, queue credentials, or secret material is exposed by this module.
The receiver serves only the two JSON projections via its existing HTTPS server.
"""
import hashlib
import json
import time
from .publish import now, write, summary
from .source_policy import public_artist_scope, scope_video, approved_original
from .youtube import normalize, read_overrides, ambiguous_artist_links, prune_stale_attribution, refresh_member_tags, with_member_careers
from .appearance_review import apply_resolution
from .content_tags import apply_tags
from .individual_activity import classify_individual
from .websub import subscription_sources, CHANNEL_ID, VIDEO_ID
from .upload_cadence import stamp

TTL = 48 * 3600
LIMIT = 500

def make_records(api, events, config, catalog):
    """Return (public replacements, terminal sequence IDs, retry sequence IDs).

    Events must originate from the receiver's verified queue. Metadata errors
    propagate so the caller retains every event. Missing videos are retryable.
    The caller commits its queue progress only after the snapshot is durable.
    """
    public = public_artist_scope(config)
    sources = subscription_sources(public, catalog)
    groups = {g['id']: g for g in public['groups']}
    members = {m['id']: m for m in public['members']}
    ready, retry, wanted = [], [], {}
    for e in events:
        if not isinstance(e, dict) or type(e.get('seq')) is not int:
            raise ValueError('Invalid queued event')
        vid, channel = e.get('videoId'), e.get('channelId')
        if not isinstance(vid,str) or not VIDEO_ID.fullmatch(vid) or not isinstance(channel,str) or not CHANNEL_ID.fullmatch(channel):
            raise ValueError('Invalid queued video/channel ID')
        if channel not in sources:
            ready.append(e['seq'])
            continue
        wanted.setdefault(vid, []).append(e)
    if len(wanted)>50:
        raise ValueError('Process at most 50 distinct IDs per batch')
    if not wanted:
        return [],ready,retry
    raw_by_id = {v['id']:v for v in api.videos(set(wanted))}
    overrides = read_overrides()['videos']
    links = ambiguous_artist_links(public)
    records=[]
    for vid, notifications in wanted.items():
        raw=raw_by_id.get(vid)
        if raw is None:
            retry.extend(e['seq'] for e in notifications)
            continue
        channel=raw.get('snippet',{}).get('channelId')
        valid=[e for e in notifications if e['channelId']==channel]
        ready.extend(e['seq'] for e in notifications)
        if not valid:
            continue
        source=sources[channel]
        if raw.get('status',{}).get('privacyStatus')!='public' or not approved_original(source):
            records.append({'id':'youtube__'+vid,'remove':True})
            continue
        override=overrides.get(vid)
        record=normalize(raw,source,public,override)
        record=prune_stale_attribution(record,source,public,override,links)
        record=scope_video(record,groups,members)
        record=refresh_member_tags(record,public)
        record=with_member_careers(apply_resolution(record,source,public),public)
        # Upcoming premieres or unresolved attributions stay in the normal archive
        # review path. Do not expose them as newly published playable videos.
        if not record['groupIds'] or record.get('liveStatus')=='upcoming':
            records.append({'id':'youtube__'+vid,'remove':True})
            continue
        record=apply_tags(record,source.get('official',False))
        individual=classify_individual(record,source,groups,members)
        if individual:
            record['individualActivity']=individual
        item=summary(record)
        item['sourceChannelId']=channel
        item['observedAt']=record['source']['collectedAt']
        records.append(item)
    return records,ready,retry

def update_feed(path, replacements, current=None):
    """Atomically publish one JSON snapshot. Single writer; no cursor mutation.

    Version and timestamp change only when visible content changes. The version
    endpoint must be derived from the same file, not a separate mutable counter.
    """
    current=time.time() if current is None else current
    old=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    def retained(v):
        at=stamp(v.get('observedAt'))
        return at is not None and 0<=current-at<=TTL
    by_id={v['id']:v for v in old.get('items',[]) if retained(v)}
    for item in replacements:
        identity=item['id']
        if item.get('remove'):
            by_id.pop(identity,None)
            continue
        previous=by_id.get(identity)
        comparable=lambda v:{k:x for k,x in v.items() if k!='observedAt'}
        if previous and comparable(previous)==comparable(item):
            continue
        if retained(item):
            by_id[identity]=item
    items=sorted(by_id.values(),key=lambda v:(v['observedAt'],v['id']),reverse=True)[:LIMIT]
    if old.get('items')==items and old.get('schemaVersion')==1:
        return old
    version=hashlib.sha256(json.dumps(items,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    visible_changed=any(by_id.get(v['id'])==v and v not in old.get('items',[]) for v in items) or any(v.get('remove') and any(p['id']==v['id'] for p in old.get('items',[])) for v in replacements)
    payload={'schemaVersion':1,'version':version,'updatedAt':now() if visible_changed or not old else old['updatedAt'],'items':items}
    write(path,payload)
    return payload

def version_projection(payload):
    return {k:payload[k] for k in ('schemaVersion','version','updatedAt')}

def process_verified_batch(api, events, config, catalog, path):
    """Existing receiver calls this after authentication. Acknowledge ready only
    after return; on any exception leave the batch queued for retry."""
    replacements, ready, retry = make_records(api, events, config, catalog)
    payload = update_feed(path, replacements)
    return {'ready': ready, 'retry': retry, 'version': payload['version']}

def public_feed_app(path, allowed_origin='https://sonarkpop.github.io'):
    """Mount these exact read-only WSGI routes in the existing HTTPS service.
    Never route the authenticated event queue through this application."""
    def app(environ, start_response):
        route = environ.get('PATH_INFO')
        method = environ.get('REQUEST_METHOD')
        headers = [('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store'),
                   ('X-Content-Type-Options','nosniff'),('Vary','Origin')]
        if environ.get('HTTP_ORIGIN') == allowed_origin:
            headers.append(('Access-Control-Allow-Origin',allowed_origin))
        status = '200 OK'
        if route not in ('/public/recent','/public/version'):
            status, value = '404 Not Found', {'error':'not found'}
        elif method not in ('GET','HEAD'):
            status, value = '405 Method Not Allowed', {'error':'method not allowed'}
            headers.append(('Allow','GET, HEAD'))
        else:
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                if payload.get('schemaVersion') != 1:
                    raise ValueError('Invalid snapshot')
                value = version_projection(payload) if route == '/public/version' else {
                    **version_projection(payload),'items':payload['items']}
            except (OSError,ValueError,KeyError,TypeError):
                status, value = '503 Service Unavailable', {'error':'feed unavailable'}
        body = json.dumps(value,ensure_ascii=False).encode('utf-8')
        headers.append(('Content-Length',str(len(body))))
        start_response(status,headers)
        return [b'' if method == 'HEAD' else body]
    return app
