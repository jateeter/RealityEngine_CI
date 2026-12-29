"""Verify portable evidence integrity and the complete synthetic qualification matrix.
Hash consistency is not independent certification or domain admission.
"""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[3]/'scripts/lib'))
from voting_set import VOTING_RUNTIMES as VOTERS

def load(name):return json.loads((ROOT/name).read_text())
def main():
 index=load('evidence.json')
 for name,want in index['filesSHA256'].items():
  assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==want,name
 source=ast.parse((ROOT/'executed-source/shared-harness.py.txt').read_text())
 cases=next(ast.literal_eval(n.value) for n in source.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='EXPECTED_CASES' for t in n.targets))
 summary=load('fresh-run/summary.json');rows=summary['results']
 ordinary=[r for r in rows if r['case']!='ALL_FIVE_VOTERS_EXECUTED']
 complete=[r for r in rows if r['case']=='ALL_FIVE_VOTERS_EXECUTED']
 assert len(complete)==1 and all(r['result']=='PASS' for r in rows)
 assert Counter((r['runtime'],r['case']) for r in ordinary)==Counter((r,c) for r in VOTERS for c in cases)
 assert summary['qualified'] and summary['taskChildrenStopped'] and summary['v003Closed']
 assert summary['milestone']=='V0.0.4' and not summary['domainAdmission'] and not summary['productionOwnershipQualification']
 for voter in VOTERS:
  assert summary['sourceProvenance'][voter]['sourceCommit']==index['mergedHeadCommits'][voter]
 probes=[x for v in VOTERS for x in load('fresh-run/'+v+'/native-rejections.json')]
 assert len(probes)==index['exactHttp409NativeProbes'] and all(x['status']==409 for x in probes)
 agreement=load('fresh-run/numeric-agreement.json')
 assert len(agreement)==index['unanimousNumericMeasures'] and all(x['ok'] for x in agreement)
 for v in VOTERS:
  restart=load('fresh-run/'+v+'/restart-between-readbacks.json')
  assert restart['blocked'] and restart['restartTriggered'] and restart['inspection']['phase']=='HOLD'
 historical=0
 for packet in index['historicalPackets']:
  parent=ROOT.parent/packet
  for name,want in json.loads((parent/'evidence.json').read_text())['filesSHA256'].items():
   assert hashlib.sha256((parent/name).read_bytes()).hexdigest()==want,(packet,name)
   historical+=1
 assert historical==index['historicalIndexedFilesVerified']
 print(json.dumps(dict(result='PASS',nativeChecks=len(rows),unanimousNumericMeasures=len(agreement),exactHttp409NativeProbes=len(probes),historicalIndexedFilesVerified=historical,domainAdmission=False)))
if __name__=='__main__':main()
