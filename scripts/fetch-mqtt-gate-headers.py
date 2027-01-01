#!/usr/bin/env python3
"""Fetch exact public declarations into a new task directory; no installation."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[1]
def download(url,digest):
    with urlopen(url,timeout=30) as response:raw=response.read(64*1024*1024+1)
    if len(raw)>64*1024*1024 or hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Pinned header archive/hash differs')
    return raw

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    if not a.output.is_absolute() or any((q/'.git').exists() for q in [a.output,*a.output.parents]):raise ValueError('New absolute task directory outside source required')
    a.output.mkdir(mode=0o700,parents=False,exist_ok=False);lock=json.loads((ROOT/'plugins/mqtt-session-gate/build-inputs.json').read_text())
    raw=download(lock['archiveURL'],lock['archiveSHA256'])
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as archive:
        for name,digest in lock['headerSHA256'].items():
            relative=Path(name)
            if relative.is_absolute() or '..' in relative.parts:raise ValueError('Header path differs')
            member=archive.getmember('mosquitto-'+lock['mosquittoCommit']+'/include/'+name)
            if not member.isfile() or member.size>1024*1024:raise ValueError('Bounded regular header required')
            data=archive.extractfile(member).read()
            if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Header content differs')
            target=a.output/'source/include'/relative;target.parent.mkdir(mode=0o700,parents=True,exist_ok=True);target.write_bytes(data)
    cjson=download(lock['cjsonDeclarationURL'],lock['cjsonHeaderSHA256']);(a.output/'cjson').mkdir(mode=0o700);(a.output/'cjson/cJSON.h').write_bytes(cjson)
    print('EXACT_PUBLIC_HEADERS_FETCHED_NOT_INSTALLED')
if __name__=='__main__':main()
