#!/usr/bin/env python3
"""Actual original SQLite/plant/process checks; forge approvals are test doubles.

Does not exercise live GitHub approval or claim native Source observation. Uses
unchanged Machines nominal fixture with synthetic native Source history.
"""
import copy
from contextlib import closing
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sqlite3
import sys
import time
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import energy_operational_reconciliation as op
from energy_governed_audit import export_binding
MACHINES = Path(os.environ['EI_OPERATIONAL_MACHINES']).resolve()
sys.path.insert(0, str(MACHINES / 'machine_factory/domains/energyInfrastructure/tools'))
from test_nominal_reconciliation import NominalFixture
import nominal_reconciliation as backend
from operating_service import inspect as service_inspect, contract


class ForgeFixture:
    """Injected, explicitly synthetic REST snapshots, never a live reviewer."""
    def __init__(self, policy, proposal):
        self.pr = {'head': {'sha': proposal['review']['headCommit']},
                   'base': {'ref': 'main', 'repo': {'full_name': policy['repository']}},
                   'draft': False, 'state': 'open', 'merged': False,
                   'user': {'id': 934513, 'login': 'fixture-author'}, 'updated_at': '2026-12-20T00:00:00Z'}
        self.reviews = [{'id': 1, 'state': 'APPROVED', 'commit_id': proposal['review']['headCommit'],
                         'user': {'id': policy['reviewer']['accountId'], 'login': policy['reviewer']['login']},
                         'body': 'Synthetic qualification approval only.\n' + op.review_marker(proposal)}]
        self.checks = {'check_runs': [{'name': 'native-arm64', 'head_sha': proposal['review']['headCommit'], 'status': 'completed', 'conclusion': 'success'}]}
        self.statuses = {'statuses': []}
        self.calls = []

    def get(self, endpoint):
        self.calls.append(endpoint)
        if endpoint.endswith('/reviews'): return copy.deepcopy(self.reviews)
        if endpoint.endswith('/check-runs'): return copy.deepcopy(self.checks)
        if endpoint.endswith('/status'): return copy.deepcopy(self.statuses)
        return copy.deepcopy(self.pr)


class OperationalTests(NominalFixture, unittest.TestCase):
    def setup_operation(self, origin='pending', **changes):
        self.make(origin, **changes)
        _, saved = self.target.inputs()
        self.binding = export_binding(self.ledger, action_id=contract()[0]['actionId'],
            source_id=saved['nativeSource']['sourceId'], authority_id=saved['authorityId'],
            enrollment_id=saved['enrollmentId'], scope='test-only-operational', client_sha='b' * 64,
            signer='synthetic-authority@fixture.invalid') if origin in ('pending', 'committed') else None
        # ACK-preserving recovery still binds the same original command bytes.
        if self.binding is None:
            record = self.ledger.command(); encoded = json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False)
            self.binding = {'kind': 'EI_GOVERNED_AUDIT_BINDING', 'bindingPurpose': 'AUDIT_CORRELATION_ONLY',
                'operationId': record['command']['id'], 'actionId': contract()[0]['actionId'],
                'writerScopeSHA256': self.scope, 'commandSHA256': hashlib.sha256(encoded.encode()).hexdigest(),
                'commandEnvelopeCanonical': encoded, 'plantBindingSHA256': self.binding_plant(),
                'expectedStateSHA256': record['command']['expectedStateSHA256'],
                'sourceId': saved['nativeSource']['sourceId'], 'authorityId': saved['authorityId'],
                'enrollmentId': saved['enrollmentId'], 'scope': 'test-only-operational', 'clientCertificateSHA256': 'b' * 64,
                'service': 'api.InternalService', 'method': 'Settings', 'operationalAuthorizationIssued': False}
        self.identity = {'kind': op.KIND, 'enabled': True, 'deploymentId': 'test-only-operational',
                         'adapter': op.PROFILE, 'simulationOnly': True, 'repository': 'jateeter/RealityEngine_CI',
                         'auditScope': self.binding['scope'], 'reviewer': {'provider': 'github', 'accountId': 101, 'login': 'synthetic-nonauthor'},
                         'requiredChecks': ['native-arm64'], 'permittedBindings': [{k: self.binding[k] for k in op.BINDING_FIELDS}],
                         'expiresAtMs': int(time.time() * 1000) + 600000}
        self.audit = {'operationId': self.binding['operationId'], 'binding': self.binding,
                      'receiptId': str(uuid.uuid4()), 'operationalAuthorizationIssued': False, 'controlAction': 'DENY'}

    def binding_plant(self): return self.ledger.command()['plantBindingSHA256']

    def prepare_operation(self):
        self.proposal = op.prepare(backend, self.target, self.binding, self.identity,
            {'repository': self.identity['repository'], 'pullRequest': 1094, 'headCommit': 'a' * 40}, self.audit)
        self.forge = ForgeFixture(self.identity, self.proposal)

    def apply(self, **kwargs):
        return op.reconcile(backend, self.target, self.binding, self.identity, self.proposal, self.forge, self.audit, **kwargs)

    def test_actual_service_retired_four_command_outcomes_without_replay_or_ack(self):
        expected = {'pending': 'ABORTED_NO_LOCAL_COMMIT', 'committed': 'COMMITTED_ACK_MISSING_RETAINED',
                    'intent-ack': 'COMMITTED_ACK_PRESERVED', 'service-ack': 'COMMITTED_ACK_PRESERVED'}
        for origin, outcome in expected.items():
            with self.subTest(origin=origin):
                self.setup_operation(origin); self.prepare_operation(); before = self.bytes()
                result = self.apply(); receipt = result['receipt']
                self.assertEqual(receipt['outcome'], outcome)
                self.assertEqual(service_inspect(self.root / 'service')[0]['stage'], 'RETIRED')
                self.assertEqual(before, self.bytes())
                self.assertEqual(op.inspect(backend, self.target), receipt)
                self.assertFalse(receipt['ackWritten']); self.assertFalse(receipt['commandRetried'])
                self.assertFalse(receipt['permissionRestored']); self.assertFalse(receipt['domainAdmission'])
                with closing(sqlite3.connect(self.root / 'service/simulation.sqlite3')) as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM ei_operational_outbox').fetchone()[0], 1)
                duplicate = self.apply()
                self.assertTrue(duplicate['idempotentReplay']); self.assertEqual(duplicate['receipt'], receipt)
                self.assertFalse(duplicate['authorizationReevaluated'])

    def test_policy_pin_disabled_expired_wildcard_and_binding_substitution(self):
        self.setup_operation()
        for change in ({'enabled': False}, {'expiresAtMs': 0}, {'adapter': 'PRODUCTION_PHYSICAL'}, {'permittedBindings': []}):
            value = {**self.identity, **change}
            with self.subTest(change=change), self.assertRaises(ValueError): op.validate_policy(value)
        for key in op.BINDING_FIELDS:
            value = copy.deepcopy(self.binding); value[key] = 'not-appointed'
            with self.subTest(field=key), self.assertRaises(ValueError): op.check_binding(self.identity, value)
        path = self.root / 'identity.json'; path.write_bytes(op.canonical(self.identity))
        self.assertEqual(op.load_policy(path, hashlib.sha256(path.read_bytes()).hexdigest()), self.identity)
        with self.assertRaises(ValueError): op.load_policy(path, '0' * 64)
        path.write_text('{"kind":"first","kind":"second"}')
        with self.assertRaises(ValueError): op.read(path)

    def test_no_reused_domain_approval_self_approval_stale_head_or_failed_check(self):
        self.setup_operation(); self.prepare_operation(); before = self.bytes()
        mutations = [lambda f: f.reviews[0].update(body='Old domain approval'),
                     lambda f: f.reviews[0]['user'].update(id=934513),
                     lambda f: f.pr['head'].update(sha='b' * 40),
                     lambda f: f.reviews[0].update(commit_id='b' * 40),
                     lambda f: f.reviews[0].update(state='DISMISSED'),
                     lambda f: f.reviews.append({**copy.deepcopy(f.reviews[0]), 'state': 'CHANGES_REQUESTED'}),
                     lambda f: f.pr.update(draft=True),
                     lambda f: f.checks['check_runs'][0].update(conclusion='skipped'),
                     lambda f: f.checks.update(check_runs=[]),
                     lambda f: f.statuses.update(statuses=[{'state': 'failure'}])]
        for mutation in mutations:
            self.forge = ForgeFixture(self.identity, self.proposal); mutation(self.forge)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): self.apply()
            self.assertEqual(service_inspect(self.root / 'service')[0]['stage'], 'ACTION_PENDING')
            self.assertEqual(before, self.bytes())

    def test_live_owner_and_unrevoked_authority_block_actual_assessment(self):
        for change in ({'leave_worker': True}, {'revoke': False}):
            with self.subTest(change=change):
                self.setup_operation(**change)
                with self.assertRaises(ValueError): self.prepare_operation()

    def test_stale_original_plant_and_wrong_audit_receipt_refused(self):
        self.setup_operation(); self.prepare_operation()
        old = self.audit; self.audit = {**old, 'receiptId': str(uuid.uuid4())}
        with self.assertRaisesRegex(ValueError, 'audit receipt'): self.apply()
        self.audit = old
        self.plant.advance_evaluation_clock(1)
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual(service_inspect(self.root / 'service')[0]['stage'], 'ACTION_PENDING')

    def test_process_crashes_before_and_after_commit_and_durable_publication(self):
        for phase in ('after_outbox_insert', 'after_service_update', 'before_commit', 'after_commit'):
            with self.subTest(phase=phase):
                self.setup_operation(); self.prepare_operation(); before = self.bytes()
                def execute():
                    def crash(at):
                        if at == phase: os._exit(77)
                    self.apply(checkpoint=crash)
                child = multiprocessing.get_context('fork').Process(target=execute); child.start(); child.join(40)
                if child.is_alive(): child.kill(); child.join(); self.fail('Owned reconciliation worker timed out')
                self.assertEqual(child.exitcode, 77)
                result = op.inspect(backend, self.target)
                self.assertEqual(result is not None, phase == 'after_commit')
                self.assertEqual(before, self.bytes())
                recovered = self.apply()
                self.assertEqual(recovered['idempotentReplay'], phase == 'after_commit')
                self.assertEqual(recovered['receipt']['serviceStage'], 'RETIRED')

    def test_original_service_metadata_substitution_refuses_readback(self):
        self.setup_operation(); self.prepare_operation(); self.apply()
        with closing(sqlite3.connect(self.root / 'service/simulation.sqlite3')) as db:
            db.execute('UPDATE service_meta SET binding=?', ('f' * 64,)); db.commit()
        with self.assertRaisesRegex(ValueError, 'metadata'): op.inspect(backend, self.target)

    def test_corrupt_durable_receipt_refuses_readback(self):
        self.setup_operation(); self.prepare_operation(); self.apply()
        with closing(sqlite3.connect(self.root / 'service/simulation.sqlite3')) as db:
            db.execute('UPDATE ei_operational_reconciliations SET receipt_sha=?', ('f' * 64,)); db.commit()
        with self.assertRaises(ValueError): op.inspect(backend, self.target)


class SourceLockTests(unittest.TestCase):
    def test_backend_drift_is_refused_before_import(self):
        import importlib.util
        import tempfile
        from unittest.mock import patch
        spec = importlib.util.spec_from_file_location('operational_cli_test', ROOT / 'energy-operational-reconciliation.py')
        cli = importlib.util.module_from_spec(spec); spec.loader.exec_module(cli)
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp); tools = repo / 'machine_factory/domains/energyInfrastructure/tools'; tools.mkdir(parents=True)
            code = tools / 'nominal_reconciliation.py'; code.write_text('# synthetic trusted source')
            lock = repo / 'source-lock.json'; lock.write_bytes(op.canonical(cli.backend_lock(repo)))
            pin = hashlib.sha256(lock.read_bytes()).hexdigest(); code.write_text('# changed source')
            with patch.object(cli.importlib, 'import_module') as imported:
                with self.assertRaisesRegex(ValueError, 'source lock'): cli.load_backend(repo, lock, pin)
                imported.assert_not_called()


if __name__ == '__main__': unittest.main()
