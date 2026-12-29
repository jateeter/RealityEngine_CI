"""Verify portable synthetic wire/native evidence; integrity is not certification."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[3]/'scripts/lib'))
from voting_set import VOTING_RUNTIMES as VOTERS


def read(name):return json.loads((ROOT/name).read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def cases(name,variable):
    source=ast.parse((ROOT/'executed-source'/name).read_text())
    return next(ast.literal_eval(n.value) for n in source.body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id==variable for t in n.targets))


def main():
    index=read('evidence.json')
    for name,want in index['filesSHA256'].items():assert sha(ROOT/name)==want,name
    native=read('fresh-run/summary.json');wire=read('fresh-run/wire-summary.json')
    assert native['qualified'] and wire['qualified'] and wire['error'] is None
    assert native['taskChildrenStopped'] and native['v003Closed'] and wire['v003Closed']
    assert wire['remainingMosquittoWorkOpen'] and wire['milestone']=='V0.0.4'
    assert all(wire[k] is False for k in ('domainAdmission','productionAuthorization','fullCorpusQualified'))
    assert native['domainAdmission'] is False and native['productionOwnershipQualification'] is False
    rows=native['results'];ordinary=[r for r in rows if r['case']!='ALL_FIVE_VOTERS_EXECUTED']
    expected=cases('shared-harness.py.txt','EXPECTED_CASES')
    assert Counter((r['runtime'],r['case']) for r in ordinary)==Counter((v,c) for v in VOTERS for c in expected)
    assert len(rows)==index['nativeChecks'] and len(rows)-len(ordinary)==1
    assert all(r['result']=='PASS' for r in rows)
    expected=cases('wire-harness.py.txt','WIRE_CASES')
    assert Counter((r['runtime'],r['case']) for r in wire['wireChecks'])==Counter((v,c) for v in VOTERS for c in expected)
    assert all(r['result']=='PASS' for r in wire['wireChecks']) and len(wire['wireChecks'])==index['wireChecks']
    broker=read('fresh-run/broker/summary.json')
    required={'EXACT_QUALIFIED_IMAGE_ID','BUSYBOX_FIXED_FLOOR','SQLITE_FIXED_FLOOR','BROKER_EFFECTIVE_NONROOT',
        'TLS13_AES256','TLS13_CHACHA','GROUP_X25519','GROUP_P384','TLS12_REFUSED','AES128_REFUSED',
        'GROUP_P521_REFUSED','WRONG_HOSTNAME_REFUSED','CONSUMER_CANNOT_WRITE','INTRUDER_DENIED',
        'FOREIGN_SESSION_DENIED','COMMANDS_DENIED','WRONG_CA_REFUSED','REVOKED_CLIENT_REFUSED',
        'NO_CLIENT_CERT_REFUSED','PLAINTEXT_REFUSED','OWNED_CONTAINERS_ABSENT','OWNED_NETWORK_ABSENT'}
    assert Counter(r['name'] for r in broker['results'])==Counter(required)
    assert broker['error'] is None and all(r['result']=='PASS' for r in broker['results'])
    assert len(broker['deliveries'])==wire['brokerDeliveries']==index['brokerDeliveries']
    receipts=read('fresh-run/wire-receipts.json')
    assert len(receipts)==index['committedReadbacks']==wire['committedReadbacks']
    assert Counter(r['runtime'] for r in receipts)==Counter({v:4 for v in VOTERS})
    assert len({(r['runtime'],r['receipt']['intentId']) for r in receipts})==len(receipts)
    for row in receipts:
        receipt,delivery=row['receipt'],row['delivery']
        assert receipt['payloadSHA256']==delivery['payloadSHA256']
        assert delivery['topic'].endswith('/telemetry/'+receipt['sourceId']) and delivery['retained'] is False
        assert receipt['sequence']==delivery['sequence']
        assert receipt['actuationAuthorized'] is False and receipt['domainAdmission'] is False
    agreement=read('fresh-run/numeric-agreement.json')
    assert len(agreement)==index['unanimousNumericMeasures'] and all(x['ok'] for x in agreement)
    for voter,repo in [('cpp','CPP'),('lsp','LSP'),('scala','Scala'),('rust','Rust'),('go','GO')]:
        assert native['sourceProvenance'][voter]['sourceCommit']==index['sourcePins'][repo]
    assert wire['sourceSHA256']==sha(ROOT/'executed-source/wire-harness.py.txt')
    assert wire['sharedHarnessSHA256']==sha(ROOT/'executed-source/shared-harness.py.txt')
    assert wire['transportProfileSHA256']==sha(ROOT/'executed-source/transport-profile.json')
    assert native['sourceProvenance']['sharedHarness']['receiverSHA256']==sha(ROOT/'executed-source/receiver.py.txt')
    assert 'sha256:'+sha(ROOT/'broker-index.json')==wire['image'].split('@')[1]
    manifest=read('broker-index.json');platform=read('broker-platform.json')
    arm=[m for m in manifest['manifests'] if m.get('platform')=={'architecture':'arm64','os':'linux'}]
    assert len(arm)==1 and arm[0]['digest']=='sha256:'+sha(ROOT/'broker-platform.json')
    assert platform['config']['digest']==index['historicalBrokerConfigID']
    historical=0
    for name,count in index['historicalPackets'].items():
        folder=ROOT.parent/name;old=json.loads((folder/'evidence.json').read_text())['filesSHA256']
        assert len(old)==count
        for path,want in old.items():assert sha(folder/path)==want,(name,path)
        historical+=len(old)
    assert historical==index['historicalIndexedFilesVerified']
    print(json.dumps(dict(result='PASS',nativeChecks=len(rows),wireChecks=len(wire['wireChecks']),
        brokerChecks=len(broker['results']),committedReadbacks=len(receipts),historicalFiles=historical)))


if __name__=='__main__':main()
