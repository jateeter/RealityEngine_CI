"""V0.0.4 exact-head GitHub authorization and real nominal service retirement.

Uses existing Machines evidence locks and reconstruction. No plant command, ACK,
Source reactivation or authority regrant. GitHub is read-only; approval is never
submitted by this module. Production identity is distinct from physical fidelity.
"""
from contextlib import ExitStack, closing
import hashlib
import http.client
import ssl
import stat
from urllib.parse import urlsplit, quote
import json
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

KIND = 'EI_OPERATIONAL_IDENTITY_POLICY'
PROFILE = 'PINNED_AC01_FIRST_WINDOW_LOCAL_SIMULATION'
DECISION = 'RETIRE_ORIGINAL_NOMINAL_SCOPE_WITHOUT_REPLAY'
TABLE = 'ei_operational_reconciliations'
EVENT = 'GOVERNED_OPERATIONAL_RECONCILIATION'
BINDING_FIELDS = ('actionId', 'writerScopeSHA256', 'plantBindingSHA256', 'sourceId',
                  'authorityId', 'enrollmentId', 'clientCertificateSHA256', 'service', 'method')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError('Duplicate evidence field')
        obj[k] = v
    return obj


def read(path):
    raw = Path(path).read_bytes()
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError('Bounded input required')
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite value')))


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Exact SHA-256 required')
    return value


def load_policy(path, expected_sha):
    raw = Path(path).read_bytes()
    if len(raw) > 65536 or hashlib.sha256(raw).hexdigest() != _sha(expected_sha):
        raise ValueError('Identity policy pin differs')
    policy = read(path)
    validate_policy(policy)
    return policy


def validate_policy(policy):
    if policy.get('kind') != KIND or policy.get('enabled') is not True:
        raise ValueError('Explicit enabled operational identity policy required')
    if policy.get('adapter') != PROFILE or policy.get('simulationOnly') is not True:
        raise ValueError('Only qualified nominal simulation adapter is implemented')
    if not re.fullmatch('[A-Za-z0-9_.:-]{1,128}', policy.get('deploymentId', '')) or not policy.get('auditScope'):
        raise ValueError('Explicit deployment and audit scope required')
    if not re.fullmatch('[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', policy.get('repository', '')):
        raise ValueError('Explicit GitHub repository required')
    reviewer = policy.get('reviewer', {})
    if reviewer.get('provider') != 'github' or type(reviewer.get('accountId')) is not int or reviewer['accountId'] <= 0 or not reviewer.get('login'):
        raise ValueError('Pinned GitHub account identity required')
    if not isinstance(policy.get('requiredChecks'), list) or not policy['requiredChecks'] or any(not isinstance(c, str) or not c for c in policy['requiredChecks']):
        raise ValueError('Explicit required successful checks required')
    bindings = policy.get('permittedBindings', [])
    if not isinstance(bindings, list) or not 1 <= len(bindings) <= 128:
        raise ValueError('Explicit bounded deployment bindings required')
    for binding in bindings:
        if set(binding) != set(BINDING_FIELDS) or any(not isinstance(v, str) or not v or '*' in v for v in binding.values()):
            raise ValueError('Exact identity binding required; no wildcards')
        for k in ('writerScopeSHA256', 'plantBindingSHA256', 'clientCertificateSHA256'):
            _sha(binding[k])
    if type(policy.get('expiresAtMs')) is not int or policy['expiresAtMs'] <= int(time.time() * 1000):
        raise ValueError('Operational identity appointment expired')
    return policy


def check_binding(policy, binding):
    validate_policy(policy)
    if binding.get('kind') != 'EI_GOVERNED_AUDIT_BINDING' or binding.get('scope') != policy['auditScope'] or binding.get('bindingPurpose') != 'AUDIT_CORRELATION_ONLY' or binding.get('operationalAuthorizationIssued') is not False:
        raise ValueError('Original audit binding required, never an execution grant')
    selected = {k: binding.get(k) for k in BINDING_FIELDS}
    if selected not in policy['permittedBindings']:
        raise ValueError('Operation is outside appointed deployment identities')
    text = binding.get('commandEnvelopeCanonical', '')
    if not isinstance(text, str) or len(text.encode()) > 4096 or hashlib.sha256(text.encode()).hexdigest() != binding.get('commandSHA256'):
        raise ValueError('Original command bytes differ')
    body = json.loads(text, object_pairs_hook=_unique)
    if body.get('plantBindingSHA256') != binding['plantBindingSHA256'] or body.get('command', {}).get('id') != binding.get('operationId') or body['command'].get('expectedStateSHA256') != binding.get('expectedStateSHA256'):
        raise ValueError('Original command joins differ')
    uuid.UUID(binding['authorityId']); uuid.UUID(binding['enrollmentId'])
    return binding


def validate_audit_record(binding, record):
    if record.get('operationId') != binding['operationId'] or record.get('binding') != binding or record.get('operationalAuthorizationIssued') is not False or record.get('controlAction') != 'DENY':
        raise ValueError('Authenticated audit operation/binding join differs')
    receipt = record.get('receiptId')
    if not isinstance(receipt, str) or str(uuid.UUID(receipt)) != receipt:
        raise ValueError('Original consumed audit receipt required')
    return receipt


def audit_request(policy, binding, path, method="GET", body=None):
    """Read exact native operation over pinned TLS 1.3 mTLS; never redirect/retry."""
    check_binding(policy, binding)
    operation_path='/energy/audit/operations/' + quote(binding['operationId'], safe='')
    if not (method=='GET' and (path==operation_path or re.fullmatch(r'/energy/audit/receipts/[0-9a-f-]{36}',path))
            or method=='POST' and re.fullmatch(r'/energy/audit/receipts/[0-9a-f-]{36}/operational-publication',path)):
        raise ValueError('Only audit lookup and receipt publication are allowed')
    config = policy['auditEndpoint']; origin = urlsplit(config['origin'])
    if origin.scheme != 'https' or not origin.hostname or origin.username or origin.password or origin.path not in ('', '/') or origin.query or origin.fragment:
        raise ValueError('Exact HTTPS audit origin required')
    cert_path = Path(config['clientCertificateFile'])
    cert_text = cert_path.read_text()
    if cert_text.count('-----BEGIN CERTIFICATE-----') != 1:
        raise ValueError('One assigned client certificate required')
    actual = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert_text)).hexdigest()
    if actual != binding['clientCertificateSHA256']:
        raise ValueError('Assigned audit client certificate differs')
    key = Path(config['clientKeyFile']); mode = key.lstat()
    if key.is_symlink() or not stat.S_ISREG(mode.st_mode) or mode.st_uid != os.getuid() or mode.st_mode & 0o077:
        raise ValueError('Owner-private TLS client key required')
    context = ssl.create_default_context(cafile=config['caFile'])
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(cert_path, key)
    conn = http.client.HTTPSConnection(origin.hostname, origin.port or 443, timeout=5, context=context)
    try:
        conn.connect()
        if hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest() != _sha(config['serverCertificateSHA256']):
            raise ValueError('Audit server certificate pin differs')
        conn.request(method, path, body=None if body is None else canonical(body), headers={'Content-Type':'application/json'})
        response = conn.getresponse(); raw = response.read(1048577)
        if response.status != 200 or len(raw) > 1048576:
            raise ValueError('Bounded authenticated native operation lookup required')
        record = json.loads(raw, object_pairs_hook=_unique)
        return record
    finally:
        conn.close()


def audit_snapshot(policy, binding):
    record=audit_request(policy,binding,'/energy/audit/operations/' + quote(binding['operationId'],safe=''))
    validate_audit_record(binding,record)
    return record


class GitHub:
    """Authenticated GET only, using the existing gh credential resolver."""
    def get(self, endpoint):
        if not endpoint.startswith('repos/') or '..' in endpoint or '?' in endpoint:
            raise ValueError('Fixed GitHub API resource required')
        result = subprocess.run(['gh', 'api', '--hostname', 'github.com', '--method', 'GET', '--paginate', '--slurp', endpoint],
                                capture_output=True, check=True, timeout=30)
        if len(result.stdout) > 4 * 1024 * 1024:
            raise ValueError('Forge response bound exceeded')
        pages = json.loads(result.stdout, object_pairs_hook=_unique)
        if all(isinstance(p, list) for p in pages):
            return [item for page in pages for item in page]
        if len(pages) != 1:
            if all(isinstance(p, dict) and 'check_runs' in p for p in pages):
                runs = [c for page in pages for c in page['check_runs']]
                if len(runs) != pages[0]['total_count']:
                    raise ValueError('Truncated check-run evidence')
                return {'check_runs': runs}
            raise ValueError('Expected one forge object')
        return pages[0]


def review_marker(proposal):
    return 'EI-OPERATIONAL-RECONCILIATION-SHA256: ' + digest(proposal)


def verify_review(policy, proposal, forge):
    validate_policy(policy)
    ref = proposal['review']
    if ref['repository'] != policy['repository'] or type(ref.get('pullRequest')) is not int or ref['pullRequest'] <= 0 or not re.fullmatch('[0-9a-f]{40}', ref.get('headCommit', '')):
        raise ValueError('Pinned review target required')
    base = f"repos/{ref['repository']}/pulls/{ref['pullRequest']}"
    before = forge.get(base)
    if before.get('head', {}).get('sha') != ref['headCommit'] or before.get('base', {}).get('ref') != 'main' or before.get('base', {}).get('repo', {}).get('full_name') != ref['repository'] or before.get('draft') is True or before.get('state') not in ('open', 'closed') or (before.get('state') == 'closed' and not before.get('merged')):
        raise ValueError('Reviewed PR changed, is draft or is not an eligible candidate')
    reviews = forge.get(base + '/reviews')
    latest = {}
    for r in reviews:
        if r.get('state') in ('APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'):
            latest[r['user']['id']] = r
    if any(r.get('state') == 'CHANGES_REQUESTED' for r in latest.values()):
        raise ValueError('Active changes-requested review blocks retirement')
    reviewer = policy['reviewer']; r = latest.get(reviewer['accountId'])
    if (not r or r.get('state') != 'APPROVED' or r.get('commit_id') != ref['headCommit']
            or r['user'].get('login') != reviewer['login'] or reviewer['accountId'] == before['user']['id']
            or review_marker(proposal) not in r.get('body', '').splitlines()):
        raise ValueError('Fresh exact-proposal approval by appointed non-author required')
    checks = forge.get(f"repos/{ref['repository']}/commits/{ref['headCommit']}/check-runs")
    # GH check-runs uses a single object. The GET client refuses truncated pages.
    if 'total_count' in checks and checks['total_count'] != len(checks.get('check_runs', [])):
        raise ValueError('Incomplete check-run response')
    checks = checks.get('check_runs', [])
    statuses = forge.get(f"repos/{ref['repository']}/commits/{ref['headCommit']}/status")
    if any(c.get('status') != 'completed' or c.get('conclusion') != 'success' for c in checks) or any(s.get('state') != 'success' for s in statuses.get('statuses', [])):
        raise ValueError('Pending, skipped or failed checks block retirement')
    if not set(policy['requiredChecks']).issubset({c['name'] for c in checks if c.get('head_sha') == ref['headCommit'] and c.get('conclusion') == 'success'}):
        raise ValueError('Required exact-head successful checks missing')
    after = forge.get(base)
    if after.get('head', {}).get('sha') != ref['headCommit'] or after.get('updated_at') != before.get('updated_at'):
        raise ValueError('Forge candidate changed during review capture')
    return {'kind': 'AUTHENTICATED_GITHUB_EXACT_HEAD_REVIEW', 'repository': ref['repository'],
            'pullRequest': ref['pullRequest'], 'headCommit': ref['headCommit'], 'author': before['user'],
            'review': r, 'checks': checks, 'statuses': statuses.get('statuses', []),
            'capturedAtMs': int(time.time() * 1000), 'humanIndependenceClaimed': False}


def _facts(backend, target, binding, stack, db):
    facts, row = backend._snapshot_nominal(stack, db, target)
    request, saved = target.inputs()
    if (facts['scope'] != binding['writerScopeSHA256'] or facts['plantBindingSHA256'] != binding['plantBindingSHA256']
            or saved['authorityId'] != binding['authorityId'] or saved['enrollmentId'] != binding['enrollmentId']
            or saved['nativeSource']['sourceId'] != binding['sourceId'] or backend.contract()[0]['actionId'] != binding['actionId']):
        raise ValueError('Original operating identity differs from audit binding')
    _, intents = backend._snapshot(stack, Path(request['directory']) / 'intent', ['SELECT command,command_sha FROM intent'])
    if len(intents[0]) != 1 or intents[0][0] != (binding['commandEnvelopeCanonical'], binding['commandSHA256']):
        raise ValueError('Original intent bytes differ from governed audit binding')
    return facts, row


def prepare(backend, target, binding, policy, review, audit_record):
    check_binding(policy, binding)
    audit_receipt_id = validate_audit_record(binding, audit_record)
    at = int(time.time() * 1000)
    with closing(backend._open_service(target)) as db, ExitStack() as stack:
        facts, _ = _facts(backend, target, binding, stack, db)
    return {'kind': 'EI_OPERATIONAL_RECONCILIATION_PROPOSAL', 'decision': DECISION,
            'nonce': os.urandom(32).hex(), 'issuedAtMs': at, 'expiresAtMs': min(at + 600000, policy['expiresAtMs']),
            'deploymentId': policy['deploymentId'], 'policySHA256': digest(policy), 'bindingSHA256': digest(binding),
            'operationId': binding['operationId'], 'auditReceiptId': audit_receipt_id, 'auditRecordSHA256': digest(audit_record), 'review': review,
            'facts': facts, 'operationalAuthorizationIssued': False, 'controlAction': 'DENY'}


def _record(backend, target, db, scope):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return None
    row = db.execute(f'SELECT receipt,receipt_sha,events_sha FROM {TABLE} WHERE scope=?', (scope,)).fetchone()
    if not row:
        return None
    receipt = json.loads(row[0], object_pairs_hook=_unique)
    service = db.execute('SELECT contract,stage,events FROM service WHERE scope=?', (scope,)).fetchone()
    events = json.loads(service[2]) if service else []
    if (digest(receipt) != row[1] or not service or service[0] != backend.contract()[1] or service[1] != 'RETIRED'
            or digest(events) != row[2] or not events or events[-1] != {'event': EVENT, 'receiptSHA256': row[1], 'outcome': receipt['outcome']}
            or digest(events[:-1]) != receipt['proposal']['facts']['expectedServiceEventsSHA256']
            or digest(receipt['proposal']) != receipt['proposalSHA256'] or digest(receipt['reviewWitness']) != receipt['reviewWitnessSHA256']):
        raise ValueError('Durable operational receipt/service history differs')
    facts = receipt['proposal']['facts']
    if db.execute('SELECT binding,contract FROM service_meta WHERE id=1').fetchone() != (facts['plantBindingSHA256'], facts['serviceContractSHA256']):
        raise ValueError('Original service metadata differs from operational receipt')
    pending = db.execute('SELECT payload,payload_sha FROM ei_operational_outbox WHERE receipt_sha=?', (row[1],)).fetchone()
    if pending != (row[0], row[1]):
        raise ValueError('Atomic operational publication record differs')
    return receipt


def inspect(backend, target):
    _, saved = target.inputs()
    with closing(backend._open_service(target)) as db:
        return _record(backend, target, db, saved['writerRevision'])


def reconcile(backend, target, binding, policy, proposal, forge, audit_record, checkpoint=lambda _: None):
    # Defensive copy: caller mutation must not change the approved transaction.
    binding, policy, proposal = json.loads(canonical([binding, policy, proposal]))
    check_binding(policy, binding)
    if validate_audit_record(binding, audit_record) != proposal.get('auditReceiptId') or digest(audit_record) != proposal.get('auditRecordSHA256'):
        raise ValueError('Original audit receipt or binding changed')
    if proposal.get('kind') != 'EI_OPERATIONAL_RECONCILIATION_PROPOSAL' or proposal.get('decision') != DECISION or proposal.get('policySHA256') != digest(policy) or proposal.get('bindingSHA256') != digest(binding) or proposal.get('operationId') != binding['operationId'] or proposal.get('deploymentId') != policy['deploymentId']:
        raise ValueError('Exact operational proposal binding required')
    if proposal.get('operationalAuthorizationIssued') is not False or proposal.get('controlAction') != 'DENY':
        raise ValueError('Reconciliation cannot grant authority')
    scope = binding['writerScopeSHA256']
    # Inspection is read-only recovery, never a fresh authorization/mutation.
    with closing(backend._open_service(target)) as db:
        old = _record(backend, target, db, scope)
        if old:
            if old['proposalSHA256'] != digest(proposal):
                raise ValueError('Different disposition already committed')
            return {'receipt': old, 'idempotentReplay': True, 'authorizationReevaluated': False}
    at = int(time.time() * 1000)
    if any(type(proposal.get(k)) is not int for k in ('issuedAtMs', 'expiresAtMs')) or not proposal['issuedAtMs'] <= at < proposal['expiresAtMs'] or not 0 < proposal['expiresAtMs'] - proposal['issuedAtMs'] <= 600000:
        raise ValueError('Fresh bounded operational proposal required')
    witness = verify_review(policy, proposal, forge)
    checkpoint('after_review')
    with closing(backend._open_service(target)) as db, ExitStack() as stack:
        old = _record(backend, target, db, scope)
        if old:
            if old['proposalSHA256'] != digest(proposal):
                raise ValueError('Conflicting concurrent reconciliation')
            return {'receipt': old, 'idempotentReplay': True, 'authorizationReevaluated': False}
        facts, row = _facts(backend, target, binding, stack, db)
        if facts != proposal['facts']:
            raise ValueError('Stale original operational evidence')
        checkpoint('after_evidence')
        if int(time.time() * 1000) >= min(proposal['expiresAtMs'], policy['expiresAtMs']) or int(time.time() * 1000) - witness['capturedAtMs'] > 30000:
            raise ValueError('Review capture or proposal expired before commit')
        receipt = {'kind': 'EI_OPERATIONALLY_RECONCILED_NOMINAL_SCOPE', 'proposal': proposal,
                   'proposalSHA256': digest(proposal), 'reviewWitness': witness, 'reviewWitnessSHA256': digest(witness),
                   'operationId': binding['operationId'], 'auditReceiptId': proposal['auditReceiptId'],
                   'outcome': facts['outcome'], 'serviceStage': 'RETIRED', 'serviceRetired': True,
                   'simulationOnly': True, 'commandRetried': False, 'ackWritten': False,
                   'plantModified': False, 'intentModified': False, 'utilityModified': False,
                   'permissionRestored': False, 'newOperatingScopeAuthorized': False,
                   'operationalAuthorizationIssued': False, 'domainAdmission': False, 'controlAction': 'DENY',
                   'nativeAuditDispositionUpdated': False, 'publicationStatus': 'PENDING_EXPLICIT_EXPORT'}
        encoded = canonical(receipt).decode(); sha = digest(receipt)
        events = json.loads(row[3]); events.append({'event': EVENT, 'receiptSHA256': sha, 'outcome': facts['outcome']})
        db.execute(f'CREATE TABLE IF NOT EXISTS {TABLE}(scope TEXT PRIMARY KEY, proposal_sha TEXT UNIQUE NOT NULL,receipt TEXT NOT NULL,receipt_sha TEXT UNIQUE NOT NULL,events_sha TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS ei_operational_outbox(receipt_sha TEXT PRIMARY KEY,payload TEXT NOT NULL,payload_sha TEXT NOT NULL)')
        db.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?)', (scope, digest(proposal), encoded, sha, digest(events)))
        db.execute('INSERT INTO ei_operational_outbox VALUES(?,?,?)', (sha, encoded, sha))
        checkpoint('after_outbox_insert')
        changed = db.execute("UPDATE service SET stage='RETIRED',events=? WHERE scope=? AND contract=? AND stage=? AND events=?",
                             (canonical(events).decode(), scope, row[1], row[2], row[3])).rowcount
        if changed != 1:
            raise ValueError('Original operating service compare-and-swap refused')
        checkpoint('after_service_update')
        _, saved = target.inputs()
        if not all(backend._ended(p) for p in [saved['pid'], *saved['workerPids'].values()]):
            raise ValueError('Original process identity reused; reconciliation blocked')
        checkpoint('before_commit'); db.commit(); checkpoint('after_commit')
        persisted = _record(backend, target, db, scope)
        if persisted != receipt:
            raise ValueError('Durable operational readback differs')
        return {'receipt': persisted, 'idempotentReplay': False, 'authorizationReevaluated': True}
