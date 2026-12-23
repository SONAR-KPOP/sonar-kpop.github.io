"""Private R2 snapshot transport using its S3-compatible API."""
import argparse
import os
from pathlib import Path
import tempfile
from .sqlite_snapshot import snapshot,digest

def upload(client,bucket,source,prefix='sonar/private'):
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'snapshot.sqlite'
        sha=snapshot(source,path)
        key=f'{prefix.rstrip("/")}/{sha}.sqlite'
        client.upload_file(str(path),bucket,key,ExtraArgs={'Metadata':{'sha256':sha}})
        return key

def restore(client,bucket,key,target):
    sha=key.rsplit('/',1)[-1].removesuffix('.sqlite')
    if len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha):
        raise ValueError('Invalid content-addressed snapshot key')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'snapshot.sqlite'
        client.download_file(bucket,key,str(path))
        if digest(path)!=sha:raise ValueError('Remote snapshot checksum mismatch')
        return snapshot(path,target,sha)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=['upload','restore'])
    p.add_argument('path',type=Path)
    p.add_argument('--key')
    a=p.parse_args()
    import boto3
    account=os.environ['SONAR_R2_ACCOUNT_ID']
    bucket=os.environ['SONAR_R2_BUCKET']
    client=boto3.client('s3',endpoint_url=f'https://{account}.r2.cloudflarestorage.com',
        region_name='auto',aws_access_key_id=os.environ['SONAR_R2_ACCESS_KEY_ID'],
        aws_secret_access_key=os.environ['SONAR_R2_SECRET_ACCESS_KEY'])
    if a.operation=='upload':print(upload(client,bucket,a.path))
    else:
        if not a.key:p.error('--key required for restore')
        print(restore(client,bucket,a.key,a.path))

if __name__=='__main__':main()
