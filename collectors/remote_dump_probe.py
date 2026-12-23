"""Bounded HTTP range probe; never download entire dump."""
import json,urllib.request,urllib.parse
BASE='https://archive.org'
ITEM='namuwiki-data-dump-20260829'
def main():
    report={'item':ITEM,'files':[]}
    try:
        with urllib.request.urlopen(BASE+'/metadata/'+ITEM,timeout=30) as r:
            raw=r.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise ValueError('metadata exceeds limit')
        files=json.loads(raw).get('files',[])
        for f in files:
            name=f.get('name','')
            if not name.lower().endswith(('.sqlite','.sqlite3','.db')):continue
            url=BASE+'/download/'+ITEM+'/'+urllib.parse.quote(name,safe='')
            row={'name':name,'size':f.get('size')}
            try:
                req=urllib.request.Request(url,headers={'Range':'bytes=0-4095','Accept-Encoding':'identity'})
                with urllib.request.urlopen(req,timeout=30) as r:
                    row.update(status=r.status,contentRange=r.headers.get('Content-Range'),acceptRanges=r.headers.get('Accept-Ranges'))
                    if r.status==206:
                        data=r.read(4096)
                        row.update(bytesRead=len(data),sqliteHeader=data.startswith(b'SQLite format 3\x00'))
                    else:row['bytesRead']=0
            except Exception as exc:row['error']=str(exc)
            report['files'].append(row)
            if len(report['files'])>=5:break
    except Exception as exc:report['error']=str(exc)
    print('SONAR_REMOTE_DUMP='+json.dumps(report,ensure_ascii=False))
    from pathlib import Path
    Path('reports/remote-dump-probe.json').write_text(json.dumps(report,indent=2),encoding='utf8')
if __name__=='__main__':main()
