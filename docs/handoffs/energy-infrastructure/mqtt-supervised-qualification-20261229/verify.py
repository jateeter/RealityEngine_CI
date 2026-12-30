"""Portable integrity and bounded semantic checks; not certification."""
import ast
from collections import Counter
import hashlib
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[3]/'scripts/lib'))
from voting_set import VOTING_RUNTIMES as VOTERS
def read(n):return json.loads((ROOT/n).read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def corrected_run(index):
    prefix='corrected-live-run/'
    live=read(prefix+'summary.json');execution=read(prefix+'execution.json')
    assert live['qualified'] and live['error'] is None and live['taskChildrenStopped']
    assert live['v003Closed'] and live['remainingMosquittoWorkOpen'] and live['milestone']=='V0.0.4'
    assert not live['productionAuthorization'] and not live['domainAdmission']
    assert execution['codeHead']==index['correctedCodeHead']
    normalized=read(prefix+'path-normalization.json')
    for name,item in normalized['files'].items():assert sha(ROOT/prefix/name)==item['publishedSHA256'],name
    for name,want in execution['sourceSHA256'].items():
        assert normalized['files']['executed-source/'+name+'.txt']['originalSHA256']==want
    assert live['sourceSHA256']==execution['sourceSHA256']['scripts/test-energy-mqtt-supervised.py']
    source=ast.parse((ROOT/prefix/'executed-source/scripts/test-energy-mqtt-supervised.py.txt').read_text())
    expected=next(ast.literal_eval(n.value) for n in source.body if isinstance(n,ast.Assign)
        and any(isinstance(t,ast.Name) and t.id=='EXPECTED_CASES' for t in n.targets))
    assert len(expected)==33
    assert Counter((r['runtime'],r['case']) for r in live['results'])==Counter((v,c) for v in VOTERS for c in expected)
    assert len(live['results'])==165 and all(r['result']=='PASS' for r in live['results'])
    agreement=read(prefix+'numeric-agreement.json');assert len(agreement)==30
    assert all(row['ok'] and set(row['values'])==set(VOTERS) and len(set(row['values'].values()))==1 for row in agreement)
    broker=read(prefix+'broker/summary.json')
    assert broker['error'] is None and len(broker['results'])==22 and all(r['result']=='PASS' for r in broker['results'])
    assert {'OWNED_CONTAINERS_ABSENT','OWNED_NETWORK_ABSENT'}<={r['name'] for r in broker['results']}
    manifest=read(prefix+'telemetry-manifest.json')
    points=[p for d in manifest['devices'] for p in d['points']]
    db=read(prefix+'retirement-db-readback.json');assert set(db)==set(VOTERS)
    receipt_ids=set();pins=read('pins.json')
    for voter,repo in zip(VOTERS,('CPP','LSP','Scala','Rust','GO')):
        assert live['sourceProvenance'][voter]['sourceCommit']==pins[repo]
        status=read(prefix+voter+'/final-status.json')
        assert status['phase']=='STOPPED' and not status['ready'] and not status['workerAlive']
        receipt=read(prefix+voter+'/subscription-retirement-receipt.json')
        assert receipt['kind']=='MQTT_SUBSCRIPTION_RETIREMENT_RECEIPT_V1'
        assert receipt['bindingSHA256']==status['bindingSHA256'] and receipt['owner']=='shared-energy'
        assert receipt['producerQuiescenceAttested'] and receipt['sourceRetirementAttested']
        assert receipt['sourceWritesIssued']==0 and not receipt['nativeSourceRetirementVerified'] and not receipt['domainAdmission']
        assert db[voter]['remainingBindingReservations']==0 and db[voter]['receipt']==receipt
        assert receipt['receiptId'] not in receipt_ids;receipt_ids.add(receipt['receiptId'])
        expected_resources={'client:'+status['clientId'],*['topic:'+t for t in status['topics']],
            *['source:'+p['sourceId'] for p in points],*['cell:'+str(p['offset']) for p in points]}
        assert Counter(r['resource'] for r in receipt['resources'])==Counter(expected_resources)
        rows=read(prefix+voter+'/delivery-receipts.json');assert len(rows)==5
        for row in rows:
            item=row['item'];delivery=row['status']['lastReceipt']
            assert delivery['payloadSHA256']==hashlib.sha256(json.dumps(item['payload'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
            assert delivery['sequence']==item['payload']['sequence'] and item['qos']==1 and not item['retain']
            assert not delivery['actuationAuthorized'] and not delivery['domainAdmission']
    return True


def main():
    index=read('evidence.json')
    for n,h in index['filesSHA256'].items():assert sha(ROOT/n)==h,n
    normalization=read('path-normalization.json')
    assert index['pathNormalizedDerivative'] and normalization['originalEvidencePreserved']
    assert normalization['kind']=='PATH_NORMALIZED_EVIDENCE_DERIVATIVE_V1'
    for name,record in normalization['files'].items():assert sha(ROOT/name)==record['publishedSHA256'],name
    # Only declared publication artifacts are evidence; Python may create ignored bytecode locally.
    for name in [*index['filesSHA256'],'evidence.json']:
        path=ROOT/name
        import re
        assert not re.search(rb'/(?:Users|home)/[^/\s\"\']+',path.read_bytes()),name
    review=read('review-corrections/summary.json')
    assert review['v003Closed'] and review['remainingMosquittoWorkOpen'] and review['milestone']=='V0.0.4'
    assert review['freshLiveQualified'] is False and all(row['exitCode']==0 for row in review['checks'])
    for name,original in review['sourceSHA256'].items():
        assert normalization['files']['review-corrections/source/'+name]['originalSHA256']==original
    blocked=read('review-corrections/blocked-live-run/summary.json')
    assert blocked['qualified'] is False and 'timed out' in blocked['error'] and blocked['taskChildrenStopped']
    s=read('fresh-run/summary.json');assert s['qualified'] and s['error'] is None
    assert s['taskChildrenStopped'] and s['v003Closed'] and s['remainingMosquittoWorkOpen']
    assert s['milestone']=='V0.0.4' and not s['productionAuthorization'] and not s['domainAdmission']
    tree=ast.parse((ROOT/'executed-source/test-energy-mqtt-supervised.py.txt').read_text())
    expected=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='EXPECTED_CASES' for t in n.targets))
    assert Counter((r['runtime'],r['case']) for r in s['results'])==Counter((v,c) for v in VOTERS for c in expected)
    assert len(s['results'])==145 and all(r['result']=='PASS' for r in s['results'])
    assert s['sourceSHA256']==sha(ROOT/'executed-source/test-energy-mqtt-supervised.py.txt')
    pins=read('pins.json')
    for v,repo in zip(VOTERS,('CPP','LSP','Scala','Rust','GO')):
        assert s['sourceProvenance'][v]['sourceCommit']==pins[repo]
        status=read('fresh-run/'+v+'/final-status.json')
        assert status['phase']=='STOPPED' and not status['ready'] and not status['workerAlive']
        receipts=read('fresh-run/'+v+'/delivery-receipts.json');assert len(receipts)==5
        for row in receipts:
            item=row['item'];receipt=row['status']['lastReceipt']
            payload=json.dumps(item['payload'],sort_keys=True,separators=(',',':')).encode()
            assert receipt['payloadSHA256']==hashlib.sha256(payload).hexdigest()
            assert receipt['sequence']==item['payload']['sequence']
            assert item['qos']==1 and item['retain'] is False
            assert not receipt['actuationAuthorized'] and not receipt['domainAdmission']
    nums=read('fresh-run/numeric-agreement.json');assert len(nums)==30
    assert all(n['ok'] and set(n['values'])==set(VOTERS) and len(set(n['values'].values()))==1 for n in nums)
    broker=read('fresh-run/broker/summary.json');assert broker['error'] is None
    assert len(broker['results'])==22 and all(r['result']=='PASS' for r in broker['results'])
    assert {'OWNED_CONTAINERS_ABSENT','OWNED_NETWORK_ABSENT'}<={r['name'] for r in broker['results']}
    assert read('failed-attempt/summary.json')['qualified'] is False
    count=0
    for folder,want in index['historicalPackets'].items():
        p=ROOT.parent/folder;old=json.loads((p/'evidence.json').read_text())['filesSHA256'];assert len(old)==want
        for n,h in old.items():assert sha(p/n)==h,(folder,n)
        count+=len(old)
    assert count==index['historicalIndexedFilesVerified']
    corrected=corrected_run(index)
    print(json.dumps(dict(result='PASS',originalRevisionNativeCases=145,unanimousMeasures=30,brokerChecks=22,committedReceipts=25,historicalFiles=count,correctedNativeCases=165,correctedLiveQualified=corrected)))
if __name__=='__main__':main()
