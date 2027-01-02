#!/usr/bin/env python3
"""Explicitly execute a bounded synthetic go-1-only observation; requires a loaded corpus.

This advances RE state. It never loads/replaces machines or activates PE Sources.
Coordinate the live window before --execute; retained raw observations stay local.
"""
from pathlib import Path
import argparse
import urllib.request,json,time,gzip,datetime,hashlib
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--execute',action='store_true',help='Required acknowledgement: advances the selected engine')
ap.add_argument('--instance-registry-url',required=True)
ap.add_argument('--canonical',type=Path,required=True)
ap.add_argument('--extra',type=Path,required=True)
ap.add_argument('--out',type=Path,required=True)
ap.add_argument('--samples',type=int,default=79)
args=ap.parse_args()
if not args.execute:ap.error('--execute and a coordinated live window are required')
if args.samples<2:ap.error('--samples must be at least 2')
p=args.out
p.mkdir(parents=True,exist_ok=False)
instance_url=args.instance_registry_url
with urllib.request.urlopen(instance_url,timeout=15) as r:instances=json.load(r)
(p/'instance-discovery.json').write_text(json.dumps(instances,indent=2)+'\n')
instance=next(i for i in instances['instances'] if i['id']=='go-1');base=instance['re_url']
def req(route,body=None):
 data=None if body is None else json.dumps(body,separators=(',',':')).encode()
 with urllib.request.urlopen(urllib.request.Request(base+route,data=data,headers={'Content-Type':'application/json'}),timeout=45) as r:return json.load(r)
state=json.load(urllib.request.urlopen(instance['pe_url']+'/api/state',timeout=15));assert state['auto']['running'] is False
machines=req('/api/machines')['machines']; dimension=req('/api/engine/stats')['stats']['dimension'];actual={m['name']:m for m in machines}
plan=[];invalid=[]
for scope,root in [('canonical',args.canonical),('localAI',args.extra)]:
 for f in sorted(root.rglob('*.json')):
  m=json.loads(f.read_bytes())['machine']; assert m['name'] in actual
  assert m['perceptualMapping']==actual[m['name']]['perceptualMapping'],m['name']
  region=m['perceptualMapping']['input'];inputs=[]
  for seq in m['inputSequences']:
   for frame in seq.get('events',[]):
    if not isinstance(frame,list) or len(frame)!=region['length'] or any(type(v) not in (int,float) for v in frame):invalid.append({'path':str(f),'frame':frame});continue
    inputs.append(frame)
  plan.append({'name':m['name'],'region':region,'frames':inputs})
assert not invalid,invalid[:3]
count=min(args.samples,max(len(x['frames']) for x in plan))
start=time.monotonic();startclock=req('/api/engine/clock');summary=[];conflicts=set();union_nonzero={'isre':set(),'osre':set()};changed={'isre':set(),'osre':set()};previous={};nonzero_max={'isre':0,'osre':0};negative=set();asserted=set();fired_names=set()
with gzip.open(p/'go1-synthetic-observations.jsonl.gz','wt') as log:
 for tick in range(count):
  vector=[0]*dimension;assigned={};conflict_this=set()
  for machine in plan:
   if tick>=len(machine['frames']):continue
   offset=machine['region']['offset']
   for j,value in enumerate(machine['frames'][tick]):
    cell=offset+j
    if cell in assigned:
     if assigned[cell]!=value:conflict_this.add(cell)
    else:assigned[cell]=value;vector[cell]=value
  result=req('/api/perceive',{'vector':vector,'compact':True,'includePerceptualSpace':False,'includeActiveRegions':False})
  step=result['stepNumber'];pair=req('/api/engine/steps/'+str(step)+'/pair?timeoutMs=5000')
  for side in ['isre','osre']:
   event=pair[side];assert event['length']==dimension
   values={x['index']:x['value'] for x in event['nonZero']}
   union_nonzero[side].update(values);nonzero_max[side]=max(nonzero_max[side],len(values))
   if side in previous:
    changed[side].update(i for i in set(values)|set(previous[side]) if values.get(i,0)!=previous[side].get(i,0))
   previous[side]=values
   if side=='osre':negative.update(i for i,v in values.items() if v==-1)
  for merge in result.get('mergeBatch',[]):
   name=merge.get('machineName');fired_names.add(name)
   if name in actual:
    r=actual[name]['perceptualMapping']['output'];asserted.update(range(r['offset'],r['offset']+r['length']))
  conflicts.update(conflict_this)
  record={'sample':tick,'stepNumber':step,'pair':pair,'result':result,'inputNonZero':[{'index':i,'value':v} for i,v in enumerate(vector) if v!=0],'conflictingInputCells':sorted(conflict_this)}
  log.write(json.dumps(record,separators=(',',':'))+'\n');log.flush()
  summary.append({'sample':tick,'stepNumber':step,'isreNonZero':len(pair['isre']['nonZero']),'osreNonZero':len(pair['osre']['nonZero']),'mergeBatchCount':len(result.get('mergeBatch',[])),'conflictingInputCells':len(conflict_this)})
  if tick%10==0:print('sample',tick+1,'of',count,'REstep',step,'elapsed',round(time.monotonic()-start,2),flush=True)
endclock=req('/api/engine/clock'); finalstats=req('/api/engine/stats'); finalnames={m['name'] for m in req('/api/machines')['machines']}; assert finalnames==set(actual)
receipt={'measurement':'BOUNDED_SYNTHETIC_FULL_CORPUS_SINGLE_ENGINE','runtime':'go-1','instanceUUID':instance.get('instance_uuid'),'dimension':dimension,'loadedMachines':len(machines),'inputPlanMachines':len(plan),'samples':len(summary),'elapsedSeconds':time.monotonic()-start,'startedClock':startclock,'finishedClock':endclock,'stepsContiguous':all(b['stepNumber']==a['stepNumber']+1 for a,b in zip(summary,summary[1:])),'statsAfter':finalstats,'nonzeroUnionCells':{k:len(v) for k,v in union_nonzero.items()},'nonzeroPeakCells':nonzero_max,'observedValueChangedCells':{k:len(v) for k,v in changed.items()},'unobservedChangeCells':{k:dimension-len(v) for k,v in changed.items()},'osreMinusOneCells':len(negative),'mergedWriterNames':len(fired_names),'declaredOutputCellsOfMergedWriters':len(asserted),'conflictingInputCells':len(conflicts),'inputPolicy':'Concatenate each machine inputSequences, align by tick, first canonical-path/localAI-path writer wins input overlap; unused windows zero. Conflicts are explicit, not a conformance oracle.','limitations':['Synthetic bounded observation; not all scenarios or states exercised.','Value-change counters distinguish transitions from nonzero presence, but not lifetime write counts.','Merged writer footprint is declaration-based; it is not a per-cell assertion mask.','OSRE -1 is retained as a legal unlatching state and counts as nonzero, not automatically as useful signal.','Existing machines and initial states retained; no reset.','No PE pushes, Source activation or agent dispatch API called by the measurement.','Only go-1 receives requests; no five-voter conformance claim.'],'safeRemovalAuthorization':False,'finishedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'samplesSummary':summary}
(p/'go1-observation-summary.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({k:v for k,v in receipt.items() if k!='samplesSummary'},indent=2))
