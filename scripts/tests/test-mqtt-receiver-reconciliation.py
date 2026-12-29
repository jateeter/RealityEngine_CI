"""Independent Source state, durable replay cursors, no retry across write ambiguity."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts/lib'))
from energy_mqtt_receiver import DurableReceiver


def load_machines(path):
    sys.path.insert(0, str(Path(path)/'scripts/energy_v004'))
    from mqtt_telemetry import TelemetryProjector, TelemetryReceiver
    from coverage import inputs
    return inputs()[0], TelemetryProjector, TelemetryReceiver


class PE:
    expected_peer_sha256 = 'a'*64
    def __init__(self):
        self.rows = {}
        self.writes = 0
        self.fail_after_write = False
    def __call__(self, method, path, body=None):
        if method == 'GET' and path == '/api/state':
            return {'assembledVector': [0.0]*64, 'auto': {'running': False}, 'globalStep': 0, 'lastPush': None}
        if method == 'GET':
            return {'sources': copy.deepcopy(list(self.rows.values()))}
        if path == '/api/reset':
            return {'success': True}
        ident = body['id'] if path == '/api/sources' else path.rsplit('/', 1)[1]
        if path == '/api/sources':
            if ident in self.rows:
                raise ValueError('existing Source')
            self.rows[ident] = copy.deepcopy(body)
        elif path.startswith('/api/sensors/'):
            self.writes += 1
            self.rows[ident].update(active=True, lastValue=body['values'])
            if self.fail_after_write:
                raise ConnectionError('Lost Source response')
        else:
            self.rows[ident].update(body)
        return {'source': copy.deepcopy(self.rows[ident])}


class Reconciliation(unittest.TestCase):
    def test_supervisor_hold_preserves_source_and_cursor_evidence(self):
        before=copy.deepcopy(self.pe.rows);prior=self.receiver.inspect()
        self.receiver.hold()
        self.assertFalse(self.receiver.ready);self.assertEqual(self.receiver.inspect()['phase'],'HOLD')
        self.assertEqual(self.pe.rows,before)
        self.assertEqual(self.receiver.inspect()['cursors'],prior['cursors'])
        self.assertEqual(self.pe.writes,0)

    def test_final_authorization_fence_precedes_native_write(self):
        row=self.row();before=copy.deepcopy(self.pe.rows)
        def fence(point):
            if point=='before-source-write':raise ValueError('authorization expired')
        with self.assertRaisesRegex(ValueError,'authorization expired'):
            self.receiver.accept(row['topic'],row['payload'],now_ms=10000,retained=False,checkpoint=fence)
        self.assertEqual(self.pe.writes,0);self.assertEqual(self.pe.rows,before)
        self.assertEqual(self.receiver.inspect()['phase'],'HOLD')
        self.assertEqual(self.receiver.inspect()['intents'][-1]['status'],'PREPARED')

    @classmethod
    def setUpClass(cls):
        cls.manifest, cls.projector, cls.validator = load_machines(MACHINES)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'receiver'
        self.pe = PE()
        self.receiver = self.open(create=True)
        self.addCleanup(lambda: self.receiver.close())
        self.receiver.provision()
        self.receiver.reconcile()

    def open(self, create=False, **change):
        kwargs = dict(owner='owner', session='s1', collector_epoch='epoch1', expected_peer_sha256='a'*64)
        kwargs.update(change)
        return DurableReceiver(self.path, self.manifest, self.validator, self.pe, create=create, **kwargs)

    def row(self, seq=1, stamp=10000):
        p = self.projector(self.manifest, owner='owner', session='s1', collector_epoch='epoch1')
        points = p.points
        snapshot = {'sequence': seq, 'receivedAtMs': stamp, 'collectorEpoch': 'epoch1',
            'clockBasis': 'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME', 'quality': 'GOOD_SYNTHETIC', 'synthetic': True,
            'values': {x['sourceId']: '0' for x in points}, 'normalizedValues': {x['sourceId']: x['bias'] for x in points}}
        return p.project(snapshot, now_ms=stamp)[0]

    def accept(self, row=None, **kwargs):
        row = row or self.row()
        return self.receiver.accept(row['topic'], row['payload'], now_ms=10001, retained=False, **kwargs)

    def reopen(self):
        self.receiver.close()
        self.receiver = self.open()

    def test_committed_replay_survives_restart_and_source_stays_inactive_until_new_observation(self):
        receipt = self.accept()
        self.reopen()
        with self.assertRaises(ValueError): self.accept(self.row(2))
        self.receiver.reconcile()
        self.assertTrue(all(not x['active'] for x in self.pe.rows.values()))
        with self.assertRaises(ValueError): self.accept()
        self.assertEqual(self.pe.writes, 1)
        self.assertEqual(self.receiver.inspect()['intents'][0]['receipt'], receipt)
        self.accept(self.row(2))
        self.assertEqual(self.pe.writes, 2)

    def native(self, now=16001, uncertainty=0, quiesced=True):
        return self.receiver.reconcile_native(producer_quiesced=quiesced,
            now_ms=lambda: now, clock_uncertainty_ms=uncertainty, exclusive_pe=True)

    def test_native_live_lease_blocks_before_any_invalidation(self):
        self.accept()
        ident = next(i for i, row in self.pe.rows.items() if row.get('active'))
        self.pe.rows[ident]['lastUpdated'] = 10000
        ttl = self.pe.rows[ident]['ttlMs']
        before = copy.deepcopy(self.pe.rows)
        self.reopen()
        for now, uncertainty in ((10000+ttl, 0), (10001+ttl, 1)):
            with self.assertRaisesRegex(ValueError, 'not provably expired'):
                self.native(now, uncertainty)
            self.assertEqual(self.pe.rows, before)
            self.assertEqual(self.receiver.inspect()['phase'], 'HOLD')
        receipt = self.native(10002+ttl, 1)
        self.assertTrue(receipt['nativeLeaseDrainVerified'])
        self.assertEqual(self.pe.writes, 1)
        # Native reset recomputes from the retained observation, not active=False.
        self.assertFalse(10002+ttl - self.pe.rows[ident]['lastUpdated'] <= ttl)
        self.assertEqual(self.pe.rows[ident]['lastValue'], before[ident]['lastValue'])

    def test_native_missing_clock_or_quiescence_holds(self):
        for kwargs in ({'quiesced': False}, {'uncertainty': -1}, {'now': True}):
            with self.assertRaises(ValueError):
                self.native(**kwargs)
            self.assertFalse(self.receiver.ready)
            self.assertEqual(self.receiver.inspect()['phase'], 'HOLD')

    def test_native_unknown_or_nonfinite_observation_clock_holds(self):
        ident = next(iter(self.pe.rows))
        for stamp in (None, float('nan'), float('inf'), float('-inf'), -1, True, 999999999):
            self.pe.rows[ident].update(lastUpdated=stamp, lastValue=[1.0])
            with self.assertRaises(ValueError):
                self.native()
            self.assertFalse(self.receiver.ready)

    def test_native_concurrent_refresh_holds_after_invalidation(self):
        original = self.pe.__class__.__call__
        ident = next(iter(self.pe.rows))
        def refresh(pe, method, path, body=None):
            result = original(pe, method, path, body)
            if method == 'PATCH':
                pe.rows[ident].update(lastUpdated=16001, lastValue=[0.5], active=True)
            return result
        with patch.object(PE, '__call__', refresh):
            with self.assertRaises(ValueError):
                self.native()
        self.assertEqual(self.receiver.inspect()['phase'], 'HOLD')
        self.assertEqual(self.pe.writes, 0)

    def test_native_shared_pe_or_foreign_source_refused_without_mutation(self):
        before = copy.deepcopy(self.pe.rows)
        with self.assertRaisesRegex(ValueError, 'Exclusive owned PE'):
            self.receiver.reconcile_native(producer_quiesced=True, now_ms=lambda: 16001,
                clock_uncertainty_ms=0)
        self.assertEqual(self.pe.rows, before)
        self.pe.rows['foreign'] = {'id': 'foreign'}
        before = copy.deepcopy(self.pe.rows)
        with self.assertRaisesRegex(ValueError, 'Exclusive owned PE'):
            self.native()
        self.assertEqual(self.pe.rows, before)

    def test_native_reset_readback_or_auto_push_failure_keeps_hold(self):
        original = PE.__call__
        for state_change in ({'assembledVector': [1.0]*64}, {'auto': {'running': True}},
                             {'globalStep': 1}, {'lastPush': {'step': 1}}):
            def changed(pe, method, path, body=None):
                result = original(pe, method, path, body)
                if method == 'GET' and path == '/api/state':
                    result.update(state_change)
                return result
            with patch.object(PE, '__call__', changed):
                with self.assertRaises(ValueError):
                    self.native()
            self.assertEqual(self.receiver.inspect()['phase'], 'HOLD')
            self.assertEqual(self.receiver.inspect()['reconciliations'][-1]['kind'],
                             'SYNTHETIC_MQTT_RECEIVER_RECONCILIATION')
            self.assertFalse(self.receiver.ready)

    def test_native_policy_is_durably_bound_and_fixture_downgrade_refused(self):
        self.receiver.close()
        self.path = Path(self.temp.name)/'native-receiver'
        self.pe.rows.clear()
        self.receiver = self.open(create=True, reconciliation_policy='native-ttl-drain')
        self.receiver.provision()
        with self.assertRaisesRegex(ValueError, 'lease-drain'):
            self.receiver.reconcile()
        self.native()
        self.receiver.close()
        with self.assertRaisesRegex(ValueError, 'binding differs'):
            self.open()
        self.receiver = self.open(reconciliation_policy='native-ttl-drain')
        self.assertEqual(self.receiver.inspect()['phase'], 'HOLD')
        self.native()

    def test_all_ambiguous_windows_quarantine_without_replaying_sensor_writes(self):
        for window in ('after-intent', 'after-source-write', 'after-source-readback', 'after-receipt-commit'):
            with self.subTest(window=window):
                row = self.row(len(self.receiver.inspect()['intents'])+1)
                def fault(point):
                    if point == window: raise RuntimeError('process interruption')
                with self.assertRaises(RuntimeError): self.accept(row, checkpoint=fault)
                writes = self.pe.writes
                self.reopen()
                self.receiver.reconcile()
                with self.assertRaises(ValueError): self.accept(row)
                self.assertEqual(self.pe.writes, writes)
                last = self.receiver.inspect()['intents'][-1]
                self.assertEqual(last['status'], 'COMMITTED' if window == 'after-receipt-commit' else 'QUARANTINED')

    def test_lost_source_response_holds_and_reconciles_without_retry(self):
        self.pe.fail_after_write = True
        with self.assertRaises(ConnectionError): self.accept()
        self.reopen()
        self.assertEqual(self.receiver.reconcile()['quarantinedIntents'], 1)
        self.assertEqual(self.pe.writes, 1)

    def test_missing_and_foreign_sources_never_recreated_or_modified(self):
        ident = next(iter(self.pe.rows))
        self.pe.rows[ident]['origin'] = 'foreign'
        before = copy.deepcopy(self.pe.rows)
        self.reopen()
        with self.assertRaises(ValueError): self.receiver.reconcile()
        self.assertEqual(self.pe.rows, before)
        self.pe.rows.pop(ident)
        with self.assertRaises(ValueError): self.receiver.reconcile()
        self.assertNotIn(ident, self.pe.rows)
        self.assertEqual(self.pe.writes, 0)

    def test_second_owner_and_changed_binding_refused(self):
        with self.assertRaises(BlockingIOError): self.open()
        self.receiver.close()
        for kwargs in ({'session': 'other'}, {'collector_epoch': 'other'}, {'expected_peer_sha256': 'b'*64}):
            with self.assertRaises(ValueError): self.open(**kwargs)
        self.receiver = self.open()

    def test_retained_expired_and_changed_epoch_do_not_consume_cursor_or_write(self):
        row = self.row()
        for change in ({'collectorEpoch': 'other'}, {'expiresAtMs': 10000}):
            bad = copy.deepcopy(row);bad['payload'].update(change)
            with self.assertRaises(ValueError): self.accept(bad)
        with self.assertRaises(ValueError):
            self.receiver.accept(row['topic'], row['payload'], now_ms=10001, retained=True)
        self.assertEqual(self.receiver.inspect()['cursors'], {})
        self.assertEqual(self.pe.writes, 0)
        self.accept()

    def test_source_creation_cannot_be_retried_or_adopted(self):
        before = copy.deepcopy(self.pe.rows)
        with self.assertRaises(ValueError): self.receiver.provision()
        self.assertEqual(self.pe.rows, before)

    def test_missing_original_database_is_not_recreated(self):
        self.receiver.close()
        self.receiver.path.rename(self.path/'retained-original.sqlite')
        with self.assertRaises(ValueError): self.open()
        self.assertFalse((self.path/'receiver.sqlite').exists())

    def test_database_outage_before_intent_cannot_publish_to_source(self):
        with patch('energy_mqtt_receiver.sqlite3.connect', side_effect=sqlite3.OperationalError('unavailable')):
            with self.assertRaises(sqlite3.OperationalError): self.accept()
        self.assertEqual(self.pe.writes, 0)
        self.assertEqual(self.receiver.inspect()['cursors'], {})

    def test_expiry_during_delivery_preflight_holds_without_source_write(self):
        with patch('energy_mqtt_receiver.time.monotonic', side_effect=[0, 6]):
            with self.assertRaisesRegex(ValueError, 'expired before Source write'): self.accept()
        self.assertEqual(self.pe.writes, 0)
        self.assertEqual(self.receiver.inspect()['intents'][0]['status'], 'PREPARED')
        self.assertEqual(self.receiver.inspect()['phase'], 'HOLD')

    def test_changed_transport_after_open_is_refused_before_delivery(self):
        self.pe.expected_peer_sha256 = 'b'*64
        with self.assertRaises(ValueError): self.accept()
        self.assertEqual(self.pe.writes, 0)

    def test_enrollment_corruption_does_not_authorize_foreign_mutation(self):
        with self.receiver.db() as db:
            ident, raw = db.execute('SELECT id,config FROM sources LIMIT 1').fetchone()
            value = json.loads(raw);value['name'] = 'foreign'
            db.execute('UPDATE sources SET config=? WHERE id=?', (json.dumps(value), ident))
        before = copy.deepcopy(self.pe.rows)
        with self.assertRaisesRegex(ValueError, 'checksum'): self.receiver.reconcile()
        self.assertEqual(before, self.pe.rows)

    def test_reconciliation_receipt_and_quarantine_commit_together_despite_lost_response(self):
        def fault(point): raise RuntimeError(point)
        with self.assertRaises(RuntimeError): self.accept(checkpoint=fault)
        with self.assertRaises(RuntimeError): self.receiver.reconcile(checkpoint=fault)
        self.reopen()
        state = self.receiver.inspect()
        self.assertEqual(state['intents'][0]['status'], 'QUARANTINED')
        receipt = state['reconciliations'][-1]
        self.assertEqual(receipt['quarantinedIntentIds'], [state['intents'][0]['id']])
        self.assertEqual(self.pe.writes, 0)
        self.assertEqual(self.receiver.reconcile()['quarantinedIntents'], 0)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--machines', required=True)
    args, remaining = parser.parse_known_args()
    MACHINES = args.machines
    unittest.main(argv=[sys.argv[0], *remaining])
