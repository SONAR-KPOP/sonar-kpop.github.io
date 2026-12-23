"""Second source pass: public group profiles, never promote ambiguous matches."""
import argparse, json, re, time, unicodedata, os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from .owner_profile_decisions import apply,mask_nonpublic,name_reconciliation
from .member_history import extend
from .dump_markdown import soup
from .collection_core import CachedSource

def norm(value):return re.sub(r'[^0-9a-z가-힣\u3040-\u30ff\u4e00-\u9fff]','',unicodedata.normalize('NFKC',str(value or '')).casefold())
def slug(value):return re.sub(r'[^a-z0-9]+','-',str(value or '').lower()).strip('-')
def parse_date(value):
    value=re.sub(r'\s*\(.*','',value).strip()
    for form in ('%B %d, %Y','%Y-%m-%d','%b %d, %Y','%m/%d/%Y'):
        try:return datetime.strptime(value,form).date().isoformat()
        except ValueError:pass
    return None
def profiles(html,group_names):
    page=soup(html)
    h1=page.find('h1')
    if not h1:return None
    allowed={norm(n) for n in group_names if n}
    if norm(h1.get_text(' ',strip=True)) not in allowed:return None
    result=[]
    for table in page.find_all('table'):
        values={}
        for row in table.find_all('tr'):
            cells=row.find_all(['td','th'],recursive=False)
            if len(cells)<2:continue
            values[norm(cells[0].get_text(' ',strip=True))]=' | '.join(c.get_text(' ',strip=True) for c in cells[1:])
        if not (values.get('fullname') or values.get('birthname') or values.get('legalname')):continue
        birth=parse_date(values.get('dateofbirth',''))
        if not birth:continue
        name=values.get('fullname') or values.get('birthname') or values.get('legalname')
        h=table.find_previous(['h2','h3','h4'])
        result.append({'name':name,'birthDate':birth,'stage':values.get('name') or values.get('stagename'),'heading':h.get_text(' ',strip=True) if h else None,'citizenship':values.get('citizenship')})
    return result

def load_page(url):
    with urlopen(Request(url,headers={'User-Agent':'SONAR profile evidence audit/1.0'}), timeout=12) as res:
        if urlsplit(res.geturl()).hostname not in ('karchives.com','www.karchives.com'):
            raise ValueError('Unexpected source host')
        return {'url':res.geturl(),'html':res.read(2*1024**2).decode('utf8',errors='replace')}

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    config=Path('config')
    bundles=[json.loads(f.read_text(encoding='utf8')) for f in sorted((config/'groups').glob('*.json'))]
    apply(bundles,config);extend(bundles,config);mask_nonpublic(bundles)
    teams={g['id']:g for g in bundles}
    rows=name_reconciliation(bundles,config)['missingNames']
    groups=defaultdict(list)
    for r in rows:groups[r['groupId']].append(r)
    cache_path=Path(os.environ.get('SONAR_COLLECTION_DB','work/collection-cache.sqlite'))
    cache_path.parent.mkdir(parents=True,exist_ok=True)
    cache=CachedSource(cache_path)
    def group_job(pair):
        gid,target=pair;g=teams[gid]
        labels=[g.get('name'),g.get('nameEn'),g.get('nameKo'),*g.get('aliases',[])]
        slugs=list(dict.fromkeys([slug(g.get('nameEn')),slug(g.get('name')),slug(gid)]))
        slugs=[s for s in slugs if s and not s.startswith('gg-')][:2]
        source=None;parsed=None;errors=[]
        for s in slugs:
            url='https://karchives.com/'+s+'/'
            try:
                page=cache.fetch('karchives-html-v1',url,load_page)
                parsed=profiles(page['html'],labels)
                if parsed is not None:source=page['url'];break
            except Exception as exc:errors.append(str(exc)[:120])
            time.sleep(.35)
        answers=[]
        for r in target:
            name_keys={norm(x) for x in [r['stage'],*r['candidates'].get('aliases',[]),r['candidates'].get('directoryName'),*[j['title'].split('(')[0] for j in r['candidates'].get('profileTitles',[])]] if x}
            exact=[]
            for obs in parsed or []:
                candidate_keys={norm(x) for x in re.split(r'\s*\|\s*',obs['name']+' | '+(obs.get('stage') or '')+' | '+(obs.get('heading') or '')) if x}
                if r.get('birthDate')==obs['birthDate'] and name_keys & candidate_keys:exact.append(obs)
            status='explicit_full_name_candidate' if len(exact)==1 else 'ambiguous' if len(exact)>1 else 'no_matching_profile' if parsed is not None else 'source_unavailable_or_not_found'
            answers.append({'id':r['id'],'group':r['group'],'stage':r['stage'],'birthDate':r.get('birthDate'),'status':status,'sourceUrl':source,'observations':exact,'errors':errors})
        return answers
    result=[];a.output.parent.mkdir(parents=True,exist_ok=True)
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for batch in pool.map(group_job,groups.items()):
                result.extend(batch)
                for r in batch:print('SECONDARY_RESULT='+json.dumps(r,ensure_ascii=False),flush=True)
                a.output.write_text(json.dumps({'summary':dict(Counter(r['status'] for r in result)),'rows':result},ensure_ascii=False,indent=2),encoding='utf8')
    finally:cache.close()
    print('SECONDARY_SUMMARY='+json.dumps(dict(Counter(r['status'] for r in result))),flush=True)
if __name__=='__main__':main()
