#!/usr/bin/env python3
"""Verify retained stage failures and proposed recovery without claiming a pass."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
H=ROOT/'docs/handoffs/energy-infrastructure'
v=json.loads((H/'chirpstack-runtime-stage-findings.json').read_text())
assert v['kind']=='V004_CHIRPSTACK_RUNTIME_STAGE_FINDINGS_NOT_QUALIFICATION'
assert len(v['installedImages'])==3
assert len(v['attempts'])==5
for row in v['attempts']:
 assert row['result'] in ('FAIL','INCOMPLETE') and row['error']
 assert hashlib.sha256((ROOT/row['failedSource']).read_bytes()).hexdigest()==row['sourceSHA256']
for flag in ('vulnerabilityScanComplete','chirpstackServerQualified','postgresqlFunctionalTlsQualified','sourceIngressQualified','domainAdmission','V003Reopened'):
 assert v[flag] is False
assert v['vulnerabilityFindingCount'] is None
assert v['candidatePostgresCorrection']['runtimeRetestPerformed'] is False
assert v['stockTransportCapabilities']['newPlaintextOrNonMtlsExceptionApproved'] is False
p=json.loads((H/'chirpstack-runtime-resource-proposal.json').read_text())
assert len(p['filesToDelete'])==1 and p['filesToDelete'][0]['path'].endswith('/mosquitto-scan-v3/cache/db/trivy.db')
assert p['approvalRequired'] and not p['executed']
assert p['scannerRetry']['memoryLimitMiB']==3072 and not p['scannerRetry']['cacheWrittenToHost']
assert p['databaseArchiveHeader']['firstMemberBytes']==2016931840
print('PASS: installed-image evidence, five retained failures and unapproved recovery proposal; qualification remains held')
