"""Publish path-normalized evidence derivatives; never mutate raw run evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def sha(raw):return hashlib.sha256(raw).hexdigest()


def portable_bytes(raw,workspace):
    text=raw.decode('utf-8')
    prefixes={str(Path(workspace).absolute()).rstrip('/'),str(Path(workspace).resolve()).rstrip('/')}
    # Do not disclose a user's home in snapshots, diagnostics or embedded JSON.
    for prefix in sorted(prefixes,key=len,reverse=True):
        text=text.replace(prefix+'/', '').replace(prefix,'workspace')
    text=re.sub(r'''/(?:Users|home)/[^/\s"'<>]+''','host-home',text)
    return text.encode('utf-8')


def pack(source,output,workspace):
    source=Path(source).resolve();output=Path(output).absolute()
    if output.exists() or output==source or source in output.parents:
        raise ValueError('New distinct output outside source evidence required')
    files=sorted(p for p in source.rglob('*') if p.is_file())
    if any(p.is_symlink() for p in source.rglob('*')):raise ValueError('Evidence symlinks refused')
    output.mkdir(mode=0o700,parents=True)
    transforms={}
    for path in files:
        name=str(path.relative_to(source))
        if name=='path-normalization.json':continue
        raw=path.read_bytes();portable=portable_bytes(raw,workspace)
        target=output/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(portable)
        if name not in ('evidence.json','verify.py'):
            transforms[name]={'originalSHA256':sha(raw),'publishedSHA256':sha(portable),'pathNormalized':raw!=portable}
    receipt={'kind':'PATH_NORMALIZED_EVIDENCE_DERIVATIVE_V1',
        'originalEvidencePreserved':True,'originalIndexSHA256':sha((source/'evidence.json').read_bytes()) if (source/'evidence.json').exists() else None,
        'publicationControlFiles':['evidence.json','verify.py'],
        'method':'Workspace-prefix removal, then home-prefix substitution. Original raw hashes are retained; transformed bytes are not asserted to be original execution bytes.',
        'files':transforms}
    (output/'path-normalization.json').write_text(json.dumps(receipt,indent=2)+'\n')
    index_path=output/'evidence.json'
    if index_path.exists():
        index=json.loads(index_path.read_text())
        index['filesSHA256']={str(p.relative_to(output)):sha(p.read_bytes()) for p in sorted(output.rglob('*')) if p.is_file() and p!=index_path}
        index['pathNormalizedDerivative']=True
        index_path.write_text(json.dumps(index,indent=2)+'\n')
    return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--workspace',required=True,type=Path);args=parser.parse_args()
    receipt=pack(args.source,args.output,args.workspace)
    print(json.dumps({'files':len(receipt['files']),'normalized':sum(r['pathNormalized'] for r in receipt['files'].values())}))


if __name__=='__main__':main()
