#!/usr/bin/env python3
"""CI-owned bounded Energy acceptance execution. Exit 2 means incomplete, never admission."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import signal
import shutil
import ssl
import _ssl
import subprocess
import sys

CI=Path(__file__).resolve().parents[1]
STATUSES=('EXECUTED_PASS_PENDING_REVIEW','EXECUTED_FAIL','BLOCKED_NOT_EXECUTED')


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(record):
    if record.get('kind')!='CANDIDATE_SIMULATED_PROVIDER_INTEGRATION_EXECUTION_NOT_ADMISSION' or not re.fullmatch('[0-9a-f]{40}',record.get('sourceCommit','')) or not re.fullmatch('[0-9a-f]{64}',record.get('sourceManifestSHA256','')):
        raise ValueError('Explicit candidate kind and source commitments required')
    rows=record['cases']
    if len(rows)!=43 or {r['caseId'] for r in rows}!={f'AC{i:02d}' for i in range(1,44)} or any(r['executionStatus'] not in STATUSES for r in rows):
        raise ValueError('All 43 distinct required case dispositions must be preserved')
    counts={s:sum(r['executionStatus']==s for r in rows) for s in STATUSES}
    if record['counts']!=counts or any(type(v) is not int for v in record['counts'].values()):raise ValueError('Forged execution counts')
    if record.get('admissionVerified') is not False or record.get('physicalCertification') is not False or record.get('caseBaselineUpdated') is not False or record.get('operatingControl')!='DENY':raise ValueError('Candidate report attempted to grant admission/control')
    return {'counts':counts,'passedPendingReviewCaseIds':[r['caseId'] for r in rows if r['executionStatus']==STATUSES[0]],'failedCaseIds':[r['caseId'] for r in rows if r['executionStatus']==STATUSES[1]],'blockedCaseIds':[r['caseId'] for r in rows if r['executionStatus']==STATUSES[2]],'authenticAdmissionVerified':False}



LIFECYCLE_SCENARIOS={'planned-island','outage-without-ai-network','trip-without-ai-network','stuck-closed','stuck-open','revoked-close-permission','phase-loss-during-close','unsupported-black-start'}
LIFECYCLE_SOURCES=['run_lifecycle_contact_scenarios.py','simulated_pcc_breaker.py','microgrid_lifecycle.py','durable_protection.py','independent_protection.py','durable_storage.py','command_intent_store.py']
LIFECYCLE_PROFILES=['generic-pcc-breaker-model.json','generic-lifecycle-envelope.json','generic-protection-profile.json']


def summarize_lifecycle(record,root,evidence):
    if (record.get('kind')!='ACTUAL_TEST_ONLY_LIFECYCLE_CONTACT_RELAY_JOIN' or record.get('result')!='PASS'
            or record.get('domainAdmission') is not False or record.get('physicalOperationPerformed') is not False
            or type(record.get('fullAcceptanceCasesRun')) is not int or record['fullAcceptanceCasesRun']!=0
            or record.get('controlAction')!='DENY' or record.get('oracleReview')!='PENDING_INDEPENDENT_REVIEW'):
        raise ValueError('Supporting lifecycle execution cannot grant full-case or admission authority')
    rows=record['scenarios']
    if len(rows)!=8 or {row['scenario'] for row in rows}!=LIFECYCLE_SCENARIOS:
        raise ValueError('All eight distinct supporting lifecycle scenarios required')
    for row in rows:
        if (row['result']!='PASS' or not row['checks'] or any(value is not True for value in row['checks'].values())
                or not re.fullmatch('[0-9a-f]{64}',row.get('traceSHA256',''))):
            raise ValueError('Incomplete supporting lifecycle checks')
        trace=evidence/row['scenario']/'trace.json'
        if trace.is_symlink() or not trace.is_file() or sha(trace)!=row['traceSHA256']:
            raise ValueError('Supporting lifecycle trace missing or changed')
    for field,names,folder in [('sourceSHA256',LIFECYCLE_SOURCES,'tools'),('profileSHA256',LIFECYCLE_PROFILES,'assets')]:
        if record[field]!={name:sha(root/folder/name) for name in names}:
            raise ValueError('Supporting lifecycle source/profile drift')
    return {'scenarioCount':8,'result':'SUPPORTING_CHECKS_PASS_PENDING_REVIEW','fullAcceptanceCasesRun':0,'authenticAdmissionVerified':False}


def run(workspace,output):
    workspace=workspace.resolve();output=output.resolve()
    if output.exists() or output.is_relative_to(workspace) or output.is_relative_to(CI):raise ValueError('New external output directory required; no source/runtime reuse')
    output.mkdir(mode=0o700,parents=False)
    root=workspace/'RealityEngine_Machines/machine_factory/domains/energyInfrastructure'
    localai=workspace/'localAIStack'
    scripts={n:root/'tools'/n for n in ['verify_package.py','report_completion.py','check_ei05_advisories.py','run_integrated_accounting.py','run_factor_provider_security.py','run_lifecycle_contact_scenarios.py']}
    pins={str(p):sha(p) for p in [Path(__file__).resolve(),*scripts.values(),CI/'scripts/lib/re_pki.py',CI/'scripts/check-transport-inventory.py',CI/'scripts/transport-bom.py',CI/'config/transport-inventory.json',CI/'config/transport-bom.json',CI/'config/transport-bom-components.json',CI/'config/transport-profile.json',localai/'services/api/core/lane_tls.py']}
    pins.update({str(p):sha(p) for p in [*(root/'tools'/name for name in LIFECYCLE_SOURCES),*(root/'assets'/name for name in LIFECYCLE_PROFILES)]})
    executables=[Path(sys.executable).resolve(),Path(_ssl.__file__).resolve()]
    for program in ['node','openssl']:
        selected=shutil.which(program)
        if not selected:raise ValueError('Required cached executable unavailable: '+program)
        executables.append(Path(selected).resolve())
    pins.update({str(p):sha(p) for p in executables})
    runtime={'python':sys.version,'linkedOpenSSL':ssl.OPENSSL_VERSION,'node':json.loads(subprocess.check_output(['node','-p','JSON.stringify(process.versions)'],text=True))}
    stages=[]
    def stage(name,args,accepted=(0,),timeout=300):
        stdout=output/(name+'.json');stderr=output/(name+'.log')
        with stdout.open('w') as out,stderr.open('w') as err:
            process=subprocess.Popen([str(a) for a in args],stdout=out,stderr=err,start_new_session=True)
            try:code=process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGTERM);process.wait(timeout=10);code=-signal.SIGTERM
        status='PASS' if code==0 else 'QUALIFICATION_BLOCKED' if code==2 and code in accepted else 'FAIL'
        result={'stage':name,'status':status,'exitCode':code,'stdout':str(stdout),'stdoutSHA256':sha(stdout),'stderr':str(stderr),'stderrSHA256':sha(stderr)}
        stages.append(result);return code in accepted
    integrity=stage('package',[sys.executable,scripts['verify_package.py']])
    diagnostics=stage('completion',[sys.executable,scripts['report_completion.py']])
    inventory=stage('transport-inventory',[sys.executable,CI/'scripts/check-transport-inventory.py'])
    bom=stage('transport-bom',[sys.executable,CI/'scripts/transport-bom.py','--check','--workspace',workspace])
    advisory=stage('advisory',[sys.executable,scripts['check_ei05_advisories.py']],accepted=(0,2))
    accounting=None
    lifecycle=None
    if integrity and diagnostics and inventory and bom:
        evidence=output/'lifecycle'
        if stage('lifecycle',[sys.executable,scripts['run_lifecycle_contact_scenarios.py'],'--output',evidence]):
            try:lifecycle=summarize_lifecycle(json.loads((evidence/'report.json').read_text()),root,evidence)
            except (OSError,ValueError,KeyError,TypeError) as error:stages.append({'stage':'lifecycle-validation','status':'FAIL','error':str(error)})
    if integrity and diagnostics and inventory and bom:
        transport=stage('factor-transport',[sys.executable,scripts['run_factor_provider_security.py'],'--test-only','--ci-root',CI,'--localai-root',localai])
    else:transport=False
    if integrity and diagnostics and inventory and bom and transport:
        evidence=output/'accounting';evidence.mkdir(mode=0o700)
        stage('accounting',[sys.executable,scripts['run_integrated_accounting.py'],'--work-dir',evidence,'--ci-root',CI,'--localai-root',localai],timeout=600)
        record=evidence/'execution.json'
        if record.is_file():
            try:accounting=summarize(json.loads(record.read_text()))
            except (OSError,ValueError,KeyError,TypeError) as error:stages.append({'stage':'accounting-validation','status':'FAIL','error':str(error)})
    unchanged=all(Path(p).is_file() and sha(Path(p))==digest for p,digest in pins.items())
    failed=any(s['status']=='FAIL' for s in stages) or not unchanged or not integrity or not diagnostics or not advisory or lifecycle is None or accounting is None or accounting['counts']['EXECUTED_FAIL']>0
    # This lane deliberately cannot convert software checks into reviewer/admission approval.
    report={'kind':'CI_ENERGY_BOUNDED_ACCEPTANCE_NOT_ADMISSION','at':datetime.now(timezone.utc).isoformat(),'result':'FAIL' if failed else 'INCOMPLETE_REQUIRES_REMAINING_CASES_AND_INDEPENDENT_ADMISSION','stages':stages,'candidateExecution':accounting,'supportingLifecycle':lifecycle,'inputPins':pins,'runtime':runtime,'inputsUnchanged':unchanged,'ciCommit':subprocess.check_output(['git','-C',str(CI),'rev-parse','HEAD'],text=True).strip(),'machinesCommit':subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip(),'nativeQuorum':'NOT_STARTED_BY_THIS_RUNNER','followers':'NOT_RUN','authenticAdmissionVerified':False,'controlAction':'DENY','limitations':['Bounded actual accounting/provider execution; no all-conduit or full-domain acceptance','No active universe, shared service, volume, installation or trust-store changes','Advisory and independent review obligations remain explicit; exit 2 is not a release pass']}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--test-only',action='store_true',required=True);a=p.parse_args()
    result=run(a.workspace,a.output);print(json.dumps(result,indent=2));raise SystemExit(1 if result['result']=='FAIL' else 2)
