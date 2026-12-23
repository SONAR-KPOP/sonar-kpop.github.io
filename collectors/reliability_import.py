"""Import only explicitly adjudicated source claims; never infer truth from agreement."""
import hashlib,json
from urllib.parse import urlsplit
from .collection_core import source_key
from .source_reliability import record_outcome

def import_reviews(conn,reviews,now):
    counts={'accepted':0,'skipped':0}
    with conn:
        for row in reviews:
            if row.get('reviewStatus') not in ('owner_adjudicated','independently_adjudicated') or type(row.get('correct')) is not bool:
                counts['skipped']+=1;continue
            if not all(row.get(k) for k in ('entityId','field','sourceUrl','reference')) or 'claimValue' not in row:
                counts['skipped']+=1;continue
            try:
                url=source_key(row['sourceUrl'])
                if not url.startswith('https://'):raise ValueError('HTTPS required')
                host=urlsplit(url).hostname.removeprefix('www.')
                if row.get('reference') in (url,row['sourceUrl']):raise ValueError('Self reference')
                claim=hashlib.sha256(json.dumps([row['entityId'],row['field'],row['claimValue']],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                record_outcome(conn,host,row['field'],claim,row['correct'],row['reference'],now)
            except (ValueError,TypeError):
                counts['skipped']+=1;continue
            counts['accepted']+=1
    return counts
