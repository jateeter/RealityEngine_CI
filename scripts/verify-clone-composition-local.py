#!/usr/bin/env python3
"""Reproduce the isolated clone PE parity gate from prebuilt checkouts.

Uses an ephemeral PKI and OS-assigned ports; no system trust changes, global
services, container volumes or pre-existing processes are modified. Evidence
and task-private keys are retained under --evidence-dir; never publish keys.
"""
import argparse,os,json,pathlib,subprocess,socket,time,ssl,urllib.request,uuid,sys,signal,tempfile,shutil,hashlib
CI=pathlib.Path(__file__).resolve().parents[1]
ROOT=CI.parent
ap=argparse.ArgumentParser(description='Launch only task-owned processes for the isolated clone-composition TLS gate; stop them when it finishes.')
ap.add_argument('--runtime-root',action='append',default=[],metavar='RUNTIME=PATH',help='Override a built voter checkout (cpp, lsp, scala, rust, go, typescript).')
ap.add_argument('--evidence-dir',type=pathlib.Path,default=None)
ap.add_argument('--java',default=str(pathlib.Path(os.environ['JAVA_HOME'])/'bin/java') if os.environ.get('JAVA_HOME') else 'java')
ap.add_argument('--node',default=shutil.which('node') or 'node')
ap.add_argument('--repeatability',action='store_true',help='Run the #398 corpus-drive repeatability gate instead of clone composition.')
ap.add_argument('--corpus-dir',type=pathlib.Path,help='Required with --repeatability; copied into the task lane.')
ap.add_argument('--fanout-case',choices=['normal','zero','full'],default='normal')
ap.add_argument('--invalid-rule-case',choices=['missing','unknown-op','out-of-range','count-mismatch'])
args=ap.parse_args()
if args.repeatability and not args.corpus_dir:ap.error("--repeatability requires --corpus-dir")
dirs={r:ROOT/('RealityEngine_'+suffix) for r,suffix in {'cpp':'CPP','lsp':'LSP','scala':'Scala','rust':'Rust','go':'GO','typescript':'Manager'}.items()}
for raw in args.runtime_root:
 runtime,sep,path=raw.partition('=')
 if not sep or runtime not in dirs:ap.error('--runtime-root must be RUNTIME=PATH for a voting runtime or typescript')
 dirs[runtime]=pathlib.Path(path).resolve()
TASK=args.evidence_dir.resolve() if args.evidence_dir else pathlib.Path(tempfile.mkdtemp(prefix='clone-composition-'))
TASK.mkdir(parents=True,exist_ok=True)
RUN=TASK/('run-'+time.strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8])
RUN.mkdir(mode=0o700)
def sha256_file(path):
 digest=hashlib.sha256()
 with path.open('rb') as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
 return digest.hexdigest()
artifacts={
 'cpp':['bin/reality_engine_server','bin/perception_engine_server'],
 'lsp':['bin/reality-engine-lsp'],
 'scala':['target/scala-2.13/reality-engine.jar','perception-engine/target/scala-2.13/perception-engine.jar'],
 'rust':['target/debug/reality-engine','target/debug/perception-engine'],
 'go':['bin/reality-engine','bin/perception-engine'],
 'typescript':['perception-engine/backend/dist/server.js'],
}
provenance={}
for runtime,repo in {**dirs,'ci':CI}.items():
 head=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
 diff=subprocess.check_output(['git','-C',str(repo),'diff','HEAD','--binary'])
 untracked=subprocess.check_output(['git','-C',str(repo),'ls-files','--others','--exclude-standard','-z']).split(b'\0')
 provenance[runtime]={'head':head,'trackedDiffSha256':hashlib.sha256(diff).hexdigest(),
  'untrackedSourceSha256':{os.fsdecode(p):sha256_file(repo/os.fsdecode(p)) for p in untracked if p and (repo/os.fsdecode(p)).is_file()},
  'artifacts':{p:sha256_file(repo/p) for p in artifacts.get(runtime,[])}}
(RUN/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
corpus=RUN/'machines';corpus.mkdir();(RUN/'empty').mkdir()
if args.repeatability:
 for source in args.corpus_dir.rglob('*.json'):
  target=corpus/source.relative_to(args.corpus_dir);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
else:
 fixture=json.loads((CI/'scripts/tests/fixtures/clone-composition-machine.json').read_text())
 if args.fanout_case=='zero':
  fixture['machine']['metadata']['interconnections']=[{'id':'probe.document-handoff','type':'document-workflow-handoff','sourceMachine':'CloneCompositionProbe','targetMachine':'SyntheticSuccessor','assetTypeId':'synthetic-asset','compositionOwner':'lifecycle','purpose':'Synthetic zero-cell clone handoff','nativeVectorWrite':False}]
 elif args.fanout_case=='full':
  rules=[r for e in fixture['machine']['metadata']['interconnections'] for r in e['fanoutNormalization']]
  first=fixture['machine']['metadata']['interconnections'][0]
  first['fanoutNormalization']=(rules*3)[:16];first['targetInputElements']=list(range(16))
  fixture['machine']['metadata']['interconnections']=[first]
 edge=fixture['machine']['metadata']['interconnections'][0]
 if args.invalid_rule_case=='missing':edge.pop('fanoutNormalization')
 elif args.invalid_rule_case=='unknown-op':edge['fanoutNormalization'][0]['op']='execute'
 elif args.invalid_rule_case=='out-of-range':edge['fanoutNormalization'][0]['outputElement']=4
 elif args.invalid_rule_case=='count-mismatch':edge['fanoutNormalization'].pop()
 (corpus/'CloneCompositionProbe.json').write_text(json.dumps(fixture))
(RUN/'integrations.json').write_text(json.dumps({'integrations':[],'sourceMappings':[]}))
base=os.environ.copy();base.update({'RE_FREE_PORTS':'true','RE_PKI_DIR':str(RUN/'pki'),'RE_TLS':'on','VECTOR_DIMENSION':'256','VECTOR_SIZE':'256','MACHINES_DIR':str(corpus),'LOCAL_AI_MACHINES_DIR':str(RUN/'empty'),'PE_SOURCE_BOOTSTRAP':'off','LOCAL_AI_BOOTSTRAP':'0','INTEGRATIONS_CONFIG':str(RUN/'integrations.json'),'TRIGGERS_ENABLED':'false','TRIGGER_DISPATCH_MODE':'dry-run','PE_FRAME_STARTER':'off','RE_KLINE_CAPTURE':'0','RE_ISRE_CAPTURE':'0','HOST':'127.0.0.1','QDRANT_URL':'https://localhost:1'})
if args.repeatability:
 manifest=ROOT/'RealityEngine_Machines/semantics/abox-manifest.json'
 shutil.copyfile(manifest,RUN/'semantics-manifest.json')
 base['SEMANTICS_MANIFEST']=str(RUN/'semantics-manifest.json')
 (RUN/'semantics-provenance.json').write_text(json.dumps({'source':str(manifest),'sha256':sha256_file(manifest)},indent=2)+'\n')
 base.update({'VECTOR_DIMENSION':'7680','VECTOR_SIZE':'7680','PE_SOURCE_BOOTSTRAP':'on','PE_SOURCE_ACTIVATE_ON_LOAD':'false','TRIGGERS_ENABLED':'true','TRIGGER_DISPATCH_LEDGER_LIMIT':'10000','RE_KLINE_CAPTURE':'1','INSTANCE_KLINE_DIR':str(RUN/'klines'),'INSTANCE_ISRE_DIR':str(RUN/'isre')})
pki=CI/'scripts/lib/re_pki.py'
subprocess.run([sys.executable,str(pki),'init'],env=base,check=True,stdout=subprocess.DEVNULL)
subprocess.run([sys.executable,str(pki),'issue','clone-harness','--kind','both','--dns','localhost','--ip','127.0.0.1'],env=base,check=True,stdout=subprocess.DEVNULL)
paths=json.loads(subprocess.check_output([sys.executable,str(pki),'paths','clone-harness'],env=base))
ctx=ssl.create_default_context(cafile=paths['ca']);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;ctx.maximum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(paths['cert'],paths['key'])
used=set();children=[];instances=[]
def port():
 while True:
  with socket.socket() as s:s.bind(('127.0.0.1',0));p=s.getsockname()[1]
  if p not in used:used.add(p);return p
def spawn(runtime,kind,p,re_url,overrides=None):
 stem={'cpp':'CPP','lsp':'LSP','scala':'Scala','rust':'Rust','go':'GO','typescript':'Manager'}[runtime]
 repo=dirs[runtime]
 uid=str(uuid.uuid4());name=('clone-'+runtime+'-'+kind+'-'+str(p)+'-'+RUN.name).lower()
 subprocess.run([sys.executable,str(pki),'issue',name,'--kind','both','--dns','localhost','--ip','127.0.0.1','--instance-uuid',uid],env=base,check=True,stdout=subprocess.DEVNULL)
 tls=json.loads(subprocess.check_output([sys.executable,str(pki),'paths',name],env=base))
 env=base.copy();env.update({'RE_TLS_CERT':tls['cert'],'RE_TLS_KEY':tls['key'],'RE_TLS_CA':tls['ca'],'RE_TLS_CRL':tls['crl'],'NODE_EXTRA_CA_CERTS':tls['ca'],'INSTANCE_CLOCK_DIR':str(RUN/'clocks'),'INSTANCE_UUID':uid,'PE_INSTANCE_UUID':uid,'INSTANCE_ID':runtime+'-1','REALITY_ENGINE_PORT':str(p),'PERCEPTION_ENGINE_PORT':str(p),'PORT':str(p),'REALITY_ENGINE_URL':re_url,'RE_URL':re_url,'DATA_PATH':str(RUN/(runtime+'-data'))})
 env.update(overrides or {})
 if runtime=='cpp':cmd=[str(repo/'bin'/('reality_engine_server'if kind=='re'else'perception_engine_server')),str(p)]+([str(corpus),base['VECTOR_DIMENSION']]if kind=='re'else[re_url,'https://localhost:1',str(RUN/'empty'),base['VECTOR_DIMENSION']])
 elif runtime=='lsp':cmd=[str(repo/'bin/reality-engine-lsp'),'reality'if kind=='re'else'perception']
 elif runtime=='scala':cmd=[args.java,'-Xmx1g','-jar',str(repo/('target/scala-2.13/reality-engine.jar'if kind=='re'else'perception-engine/target/scala-2.13/perception-engine.jar'))]
 elif runtime in ('go','rust'):cmd=[str(repo/('bin'if runtime=='go'else'target/debug')/('reality-engine'if kind=='re'else'perception-engine'))]
 else:repo=repo/'perception-engine/backend';cmd=[args.node,str(repo/'dist/server.js')]
 log=open(RUN/(runtime+'-'+kind+'.log'),'w');child=subprocess.Popen(cmd,cwd=repo,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);children.append(child)
 return child
def ready(child,url):
 until=time.monotonic()+90
 while time.monotonic()<until:
  if child.poll() is not None:raise RuntimeError(f'child exited {child.returncode}: {url}')
  try:
   with urllib.request.urlopen(url+'/api/health',context=ctx,timeout=2) as r:
    if r.status==200:return
  except Exception:time.sleep(.2)
 raise RuntimeError('not ready: '+url)
def bootstrap_policy(re_url):
 """Check a fresh TS process with boot interning disabled, then dynamic interning
 and the explicitly requested auto driver. No deployed process is addressed."""
 def call(method,url,body=None):
  request=urllib.request.Request(url,method=method,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
  with urllib.request.urlopen(request,context=ctx,timeout=60) as response:return json.load(response)
 def clock():
  value=call('GET',re_url+'/api/engine/clock');return {k:value[k] for k in ['commit','step']}
 p=port();url=f'https://localhost:{p}'
 child=spawn('typescript','pe',p,re_url,{'PE_SOURCE_BOOTSTRAP':'off','DATA_PATH':str(RUN/'typescript-off-data')})
 ready(child,url);before=clock();time.sleep(1.3)
 sources=call('GET',url+'/api/sources')['sources'];state=call('GET',url+'/api/state')
 assert not sources and not state['auto']['running'] and clock()==before,'PE_SOURCE_BOOTSTRAP=off must not intern or drive'
 boot=call('POST',url+'/api/sources/bootstrap-from-machines',{})
 assert boot['created']>0,'dynamic bootstrap must still intern when boot interning is disabled'
 time.sleep(1.3)
 assert not call('GET',url+'/api/state')['auto']['running'] and clock()==before,'dynamic bootstrap must not start a driver'
 call('POST',url+'/api/auto/start',{'intervalMs':1000})
 until=time.monotonic()+15
 while clock()['commit']==before['commit'] and time.monotonic()<until:time.sleep(.1)
 call('POST',url+'/api/auto/stop',{})
 time.sleep(.3);stopped=clock();time.sleep(1.3)
 assert stopped['commit']>before['commit'] and clock()==stopped and not call('GET',url+'/api/state')['auto']['running'],'explicit auto start/stop must remain effective'
 (RUN/'bootstrap-policy.json').write_text(json.dumps({'passed':True,'offInterned':len(sources),'dynamicCreated':boot['created'],'explicitAutoCommits':stopped['commit']-before['commit']},indent=2)+'\n')
 print('PASS: bootstrap off, dynamic interning and explicit auto start/stop',flush=True)
try:
 for runtime in ['cpp','lsp','scala','rust','go','typescript']:
  rp,pp=port(),port();re_url=f'https://localhost:{rp}';pe_url=f'https://localhost:{pp}'
  rechild=spawn('cpp'if runtime=='typescript'else runtime,'re',rp,re_url);ready(rechild,re_url)
  pechild=spawn(runtime,'pe',pp,re_url);ready(pechild,pe_url)
  i={'id':runtime+'-1','runtime':runtime,'re_url':re_url,'pe_url':pe_url}
  if runtime=='typescript':i['role']='follower'
  instances.append(i);print(runtime,'ready',re_url,pe_url,flush=True)
 inventory=RUN/'instance-registry.json';inventory.write_text(json.dumps({'purpose':'pe-repeatability-isolated' if args.repeatability else 'clone-composition-isolated','instances':instances},indent=2))
 env=base.copy();env.update({'RE_HARNESS_TLS_CA':paths['ca'],'RE_HARNESS_TLS_CERT':paths['cert'],'RE_HARNESS_TLS_KEY':paths['key']})
 report=RUN/'report.json';print('Evidence:',RUN,flush=True)
 command=[sys.executable,str(CI/('scripts/regression-pe-repeatability.py' if args.repeatability else 'scripts/regression-clone-composition.py')),'--instance-registry-file',str(inventory),'--out',str(report)]
 if not args.repeatability:command+=['--fanout-case',args.fanout_case]
 if args.invalid_rule_case:command+=['--invalid-rule-case',args.invalid_rule_case]
 result=subprocess.run(command,env=env)
 if args.repeatability and result.returncode==0:bootstrap_policy(next(i['re_url'] for i in instances if i['runtime']=='typescript'))
 (TASK/'latest-run.txt').write_text(str(RUN)+'\n')
 sys.exit(result.returncode)
finally:
 for child in reversed(children):
  if child.poll() is None:os.killpg(child.pid,signal.SIGTERM)
 for child in children:
  try:child.wait(timeout=5)
  except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
