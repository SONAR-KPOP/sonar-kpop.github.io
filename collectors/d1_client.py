"""Read-only Cloudflare D1 connection inspection; no production writes."""
import argparse
import json
import os
import re
from urllib.request import Request,urlopen

class D1Client:
    def __init__(self,account,database,token,opener=urlopen):
        if not re.fullmatch(r'[0-9a-fA-F]{32}',account):
            raise ValueError('Invalid Cloudflare account ID')
        if not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',database):
            raise ValueError('Invalid D1 database ID')
        self.url=f'https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query'
        self.token=token
        self.opener=opener

    def inspect(self):
        sql="SELECT name,type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name"
        req=Request(self.url,data=json.dumps({'sql':sql,'params':[]}).encode(),
                    headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json'},method='POST')
        with self.opener(req,timeout=30) as response:
            body=json.load(response)
        if not body.get('success') or not all(r.get('success') for r in body.get('result',[])):
            raise RuntimeError('D1 inspection failed')
        results=body.get('result',[])
        if len(results)!=1:raise RuntimeError('Unexpected D1 response')
        return results[0].get('results',[])

def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    client=D1Client(os.environ['SONAR_D1_ACCOUNT_ID'],os.environ['SONAR_D1_DATABASE_ID'],os.environ['SONAR_D1_API_TOKEN'])
    print(json.dumps(client.inspect(),ensure_ascii=False))

if __name__=='__main__':main()
