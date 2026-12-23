"""Remote Markdown source adapter for the verified Archive.org snapshot."""
import apsw,zlib,re
from .remote_dump_schema import RemoteVFS

class RemoteWikiClient:
    def __init__(self):
        self.vfs=RemoteVFS()
        self.conn=apsw.Connection('remote.sqlite',flags=apsw.SQLITE_OPEN_READONLY,vfs='sonar_remote')
    def article(self,title):
        row=self.conn.execute('SELECT title,md,last_modified FROM docs INDEXED BY ix_title WHERE title=?',(title,)).fetchone()
        if not row:return {'found':False,'title':title}
        decoder=zlib.decompressobj()
        body=decoder.decompress(row[1],8*1024*1024+1)
        if len(body)>8*1024*1024 or not decoder.eof:raise ValueError('Document exceeds limit or invalid codec')
        return {'found':True,'title':row[0],'text':body.decode('utf8'),'lastModified':row[2],'snapshot':'2026-08-29','license':'CC BY-NC-SA 2.0 KR'}
    def close(self):
        self.conn.close()
        self.vfs.unregister()

def profile_lines(markdown):
    """Convert simple Markdown table labels into conservative candidate lines."""
    labels={'본명','출생','데뷔','소속사','소속 그룹','국적'}
    out=[]
    for line in markdown.splitlines()[:500]:
        if not line.strip().startswith('|'):continue
        cells=[x.strip() for x in line.strip().strip('|').split('|')]
        if len(cells)<2:continue
        label=re.sub(r'[*_` ]','',cells[0])
        match=next((x for x in labels if x.replace(' ','')==label),None)
        if match:
            value=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',cells[1])
            value=re.sub(r'[*_`]','',value).strip()
            if value:out.append(match+': '+value)
    if out:return '\n'.join(out)
    from html.parser import HTMLParser
    class Tables(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.depth=0;self.rows=[];self.row=None;self.cell=None
        def handle_starttag(self,tag,attrs):
            if tag=='table':self.depth+=1
            if self.depth!=1:return
            if tag=='tr':self.row=[]
            elif tag in ('td','th') and self.row is not None:self.cell=[]
            elif tag=='br' and self.cell is not None:self.cell.append(' ')
        def handle_data(self,data):
            if self.depth==1 and self.cell is not None:self.cell.append(data)
        def handle_endtag(self,tag):
            if self.depth==1:
                if tag in ('td','th') and self.cell is not None:
                    self.row.append(' '.join(''.join(self.cell).split()));self.cell=None
                elif tag=='tr' and self.row is not None:
                    self.rows.append(self.row);self.row=None
            if tag=='table':self.depth=max(0,self.depth-1)
    for line in markdown.splitlines()[:150]:
        if '<table' not in line:continue
        parser=Tables();parser.feed(line)
        fields={}
        for row in parser.rows:
            if len(row)<2:continue
            label=row[0].strip()
            if label in labels and row[1]:fields.setdefault(label,row[1])
        if len(fields)>=2:
            return '\n'.join(k+': '+v for k,v in fields.items())
    return ''

def group_intro_lines(markdown):
    """Only use an explicit debut statement in the overview, not later career prose."""
    import re
    for line in markdown.splitlines()[:150]:
        if re.match(r'^##\s+2',line):break
        plain=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',line)
        match=re.match(r'^\s*(\d{4}년\s*\d{1,2}월\s*\d{1,2}일)에?\s*데뷔한\s+(.{1,100}?)\s*소속의',plain)
        if match:return '데뷔: '+match[1]+'\n소속사: '+match[2]
    return ''
