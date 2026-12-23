"""Read-only remote SQLite schema inspection with strict transfer budget."""
import apsw,urllib.request,re,json
URL='https://archive.org/download/namuwiki-data-dump-20260829/namu-md.sqlite'
SIZE=23697330176
BLOCK=65536
LIMIT=50*1024*1024
class RemoteFile:
    def __init__(self):
        self.cache={};self.transferred=0;self.requests=0
    def xRead(self,amount,offset):
        if offset<0 or offset+amount>SIZE:raise apsw.IOError('out of range')
        result=bytearray()
        while amount:
            start=offset//BLOCK*BLOCK
            end=min(start+BLOCK,SIZE)-1
            if start not in self.cache:
                length=end-start+1
                if self.transferred+length>LIMIT:raise apsw.IOError('transfer budget exceeded')
                req=urllib.request.Request(URL,headers={'Range':f'bytes={start}-{end}','Accept-Encoding':'identity'})
                with urllib.request.urlopen(req,timeout=25) as r:
                    if r.status!=206 or r.headers.get('Content-Range')!=f'bytes {start}-{end}/{SIZE}':raise apsw.IOError('invalid range')
                    self.transferred+=length;self.requests+=1
                    data=r.read(length)
                    if len(data)!=length:raise apsw.IOError('short range')
                    self.cache[start]=data
            data=self.cache[start];pos=offset-start;n=min(amount,len(data)-pos)
            result.extend(data[pos:pos+n]);offset+=n;amount-=n
        return bytes(result)
    def xFileSize(self):return SIZE
    def xClose(self):pass
    def xLock(self,level):pass
    def xUnlock(self,level):pass
    def xCheckReservedLock(self):return False
    def xFileControl(self,op,ptr):return False
    def xSectorSize(self):return 4096
    def xDeviceCharacteristics(self):return apsw.SQLITE_IOCAP_IMMUTABLE
class RemoteVFS(apsw.VFS):
    def __init__(self):
        super().__init__('sonar_remote','')
        self.file=RemoteFile()
    def xOpen(self,name,flags):
        if not flags[0]&apsw.SQLITE_OPEN_MAIN_DB:raise apsw.CantOpenError('main db only')
        flags[1]=apsw.SQLITE_OPEN_READONLY
        return self.file
    def xAccess(self,name,flags):return False
def main():
    vfs=RemoteVFS();report={}
    try:
        conn=apsw.Connection('remote.sqlite',flags=apsw.SQLITE_OPEN_READONLY,vfs='sonar_remote')
        try:
            report['schema']=list(conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type IN ('table','index')"))
            report['metadata']=list(conn.execute('SELECT k,substr(v,1,300) FROM meta LIMIT 30'))
            report['documents']=[]
            import time
            for title in ('아이유','IVE','aespa','아이브','에스파'):
                start=time.monotonic();before=vfs.file.transferred
                plan=list(conn.execute('EXPLAIN QUERY PLAN SELECT md FROM docs WHERE title=?',(title,)))
                row=conn.execute('SELECT title,md,md_len,last_modified FROM docs INDEXED BY ix_title WHERE title=?',(title,)).fetchone()
                item={'title':title,'found':row is not None,'plan':plan}
                if row:
                    blob=row[1]
                    item.update(blobBytes=len(blob),header=bytes(blob[:16]).hex() if isinstance(blob,bytes) else 'text',mdLen=row[2],lastModified=row[3])
                    import gzip,zlib
                    for codec,decode in [('utf8',lambda b:b.decode('utf8')),('gzip',lambda b:gzip.decompress(b).decode('utf8')),('zlib',lambda b:zlib.decompress(b).decode('utf8'))]:
                        try:
                            body=decode(blob) if isinstance(blob,bytes) else blob
                            item.update(codec=codec,decodedChars=len(body),sample=body[:400])
                            break
                        except (ValueError,OSError,zlib.error):continue
                item.update(bytesRead=vfs.file.transferred-before,seconds=round(time.monotonic()-start,3))
                report['documents'].append(item)
            report['status']='document_trial_completed'
        finally:conn.close()
    except Exception as exc:report.update(status='failed',error=str(exc))
    report.update(bytesRead=vfs.file.transferred,requests=vfs.file.requests)
    print('SONAR_REMOTE_SCHEMA='+json.dumps(report,ensure_ascii=False))
    from pathlib import Path
    Path('reports/remote-dump-schema.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':main()
