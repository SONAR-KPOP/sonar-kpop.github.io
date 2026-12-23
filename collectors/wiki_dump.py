"""Read-only local wiki dump access with explicit schema mapping."""
import sqlite3,re
from pathlib import Path

def identifier(value):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',value):
        raise ValueError('Invalid SQLite identifier')
    return '"'+value+'"'

class DumpClient:
    def __init__(self,path,table,title_column,text_column,decoder=None):
        path=Path(path).resolve()
        if not path.is_file():raise FileNotFoundError(path)
        self.conn=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
        self.table=identifier(table)
        self.title=identifier(title_column)
        self.body=identifier(text_column)
        self.decoder=decoder
        try:
            self.conn.execute(f'SELECT {self.title},{self.body} FROM {self.table} LIMIT 0')
        except Exception:
            self.conn.close()
            raise

    def article(self,title):
        rows=self.conn.execute(f'SELECT {self.body} FROM {self.table} WHERE {self.title}=? LIMIT 2',(title,)).fetchall()
        if len(rows)>1:raise ValueError('Ambiguous dump title')
        if not rows:return {'found':False,'title':title}
        body=rows[0][0]
        if self.decoder:body=self.decoder(body)
        if not isinstance(body,str):raise ValueError('Dump codec must be configured')
        return {'found':True,'title':title,'text':body}

    def close(self):self.conn.close()

def inspect(path):
    path=Path(path).resolve()
    if not path.is_file():raise FileNotFoundError(path)
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as conn:
        return conn.execute("SELECT name,sql FROM sqlite_master WHERE type IN ('table','index') ORDER BY name").fetchall()

if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser()
    parser.add_argument('path')
    print(json.dumps(inspect(parser.parse_args().path),ensure_ascii=False,indent=2))
