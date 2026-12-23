import json
from .remote_wiki_client import RemoteWikiClient,profile_lines,group_intro_lines
from .namuwiki import extract_candidates
def main():
    client=RemoteWikiClient()
    try:
        rows=[]
        for title,solo in [('아이유',True),('IVE',False),('aespa',False)]:
            doc=client.article(title)
            body=doc.get('text','')
            lines=profile_lines(body)
            if not solo and not extract_candidates(lines,False).get('groupDebutDate'):
                lines=group_intro_lines(doc.get('text','')) or lines
            rows.append({'title':title,'found':doc['found'],'candidates':extract_candidates(lines,solo),'labelCount':len(lines.splitlines())})
        print('SONAR_REMOTE_EXTRACTION='+json.dumps({'rows':rows,'bytesRead':client.vfs.file.transferred,'requests':client.vfs.file.requests},ensure_ascii=False))
        if [row['candidates'].get('soloDebutDate' if row['title']=='아이유' else 'groupDebutDate') for row in rows]!=['2008-09-18','2021-12-01','2020-11-17']:
            raise RuntimeError('Expected debut date extraction missing')
    finally:client.close()
if __name__=='__main__':main()
