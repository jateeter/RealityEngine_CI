"""Component qualification: actual owned thread joins and native API test double.

No live broker, BACnet/SC peer or native engine is claimed by these tests.
"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
from scoped_source_cleanup import ExclusiveMqttCleanup, cleanup_bacnet_fleet

PIN = '1' * 64
IDENTITY = dict(clientId='owned-client', brokerHost='loopback', brokerPort=18883)
MAPPINGS = {'enabled': True, 'mappings': [{'id': 'mapping', 'topicFilter': 'owned/topic', 'counters': {'received': 1}}]}


def config(ident='owned', protocol='bacnet'):
    return dict(id=ident, sensorId=ident, name=protocol+':'+ident+':owner:owner',
                type='sensor', origin=protocol, ttlMs=1000,
                region={'offset': 2, 'length': 1}, active=True)


class PE:
    expected_peer_sha256 = PIN

    def __init__(self):
        self.rows = {'foreign': config('foreign', 'other')}
        self.status = {'enabled': False}
        self.mapping = deepcopy(MAPPINGS)
        self.calls = []
        self.retain_delete = False
        self.ambiguous = False
        self.reappear = False
        self.on_patch = None

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        if method == 'GET' and path == '/api/sources':
            return {'sources': deepcopy(list(self.rows.values()))}
        if method == 'GET' and path == '/api/mqtt/status':
            return deepcopy(self.status)
        if method == 'GET' and path == '/api/mqtt/mappings':
            return deepcopy(self.mapping)
        if path == '/api/mqtt/disable':
            self.status = {'enabled': False}
            return {'success': True, 'enabled': False}
        ident = path.rsplit('/', 1)[1]
        if method == 'POST' and path == '/api/sources':
            self.rows[body['id']] = deepcopy(body)
            return {'source': deepcopy(body)}
        if method == 'PATCH':
            self.rows[ident].update(body)
            if self.on_patch:
                self.on_patch(self, ident)
            return {'source': deepcopy(self.rows[ident])}
        if method == 'DELETE':
            if not self.retain_delete:
                old = self.rows.pop(ident)
                if self.reappear:
                    self.rows[ident] = old
            if self.ambiguous:
                raise TimeoutError('Lost delete response')
            return {'success': True}
        raise AssertionError((method, path))

    def writes(self):
        return [c for c in self.calls if c[0] != 'GET']


class CleanupTests(unittest.TestCase):
    def bacnet(self):
        pe = PE();pe.rows['owned'] = config()
        entries = {'owned': {'stage': 'CONFIRMED', 'config': config()}}
        enrollment = SimpleNamespace(peer=PIN, store=SimpleNamespace(owner_id='owner'), entries=lambda: deepcopy(entries))
        bridge = SimpleNamespace(enrollment=enrollment, owned=['owned'], latest={'old': True})
        fleet = SimpleNamespace(lock=threading.RLock(), bridges={'device': bridge}, latest={'old': True})
        event = threading.Event();event.set()
        return pe, entries, enrollment, bridge, fleet, event

    def mqtt(self):
        pe = PE();session = ExclusiveMqttCleanup(pe, PIN, 'owner', IDENTITY, MAPPINGS)
        pe.status = dict(enabled=True, **IDENTITY)
        source = config(protocol='mqtt');pe.rows['owned'] = deepcopy(source)
        session.enroll([source]);return pe, session

    def test_bacnet_cleanup_reads_absence_preserves_foreign_and_enrollment(self):
        pe, entries, enrollment, bridge, fleet, event = self.bacnet();before = deepcopy(entries);foreign = deepcopy(pe.rows['foreign'])
        result = cleanup_bacnet_fleet(fleet, enrollment, pe, PIN, event, [])
        self.assertTrue(result['ownedSourcesAbsent']);self.assertFalse(result['covSubscriptionsUsed'])
        self.assertEqual(entries, before);self.assertEqual(pe.rows, {'foreign': foreign});self.assertEqual(bridge.owned, [])
        self.assertIsNone(fleet.latest);self.assertFalse(result['serviceRetirementAuthorized'])

    def test_bacnet_requires_stop_event(self):
        pe, _, e, _, f, event = self.bacnet();event.clear()
        with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [])
        self.assertEqual(pe.writes(), [])

    def test_bacnet_actual_live_thread_blocks_then_join_qualifies(self):
        pe, _, e, _, f, event = self.bacnet();release = threading.Event()
        thread = threading.Thread(target=release.wait);thread.start()
        try:
            with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [thread])
            self.assertEqual(pe.writes(), [])
        finally:release.set();thread.join()
        self.assertTrue(cleanup_bacnet_fleet(f, e, pe, PIN, event, [thread])['ownedSourcesAbsent'])

    def test_unconfirmed_or_incomplete_enrollment_refuses_all_writes(self):
        for kind in ('unconfirmed', 'missing', 'foreign-owner'):
            with self.subTest(kind=kind):
                pe, entries, e, _, f, event = self.bacnet()
                if kind == 'unconfirmed':entries['owned']['stage'] = 'PREPARED'
                if kind == 'missing':entries['another'] = deepcopy(entries['owned'])
                if kind == 'foreign-owner':entries['owned']['config']['name'] = 'bacnet:owned:owner:other'
                with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [])
                self.assertEqual(pe.writes(), [])

    def test_replacement_source_refused_before_patch(self):
        pe, _, e, _, f, event = self.bacnet();pe.rows['owned']['region']['offset'] = 99
        with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [])
        self.assertEqual(pe.writes(), [])

    def test_delete_ack_without_absence_never_succeeds(self):
        pe, _, e, bridge, f, event = self.bacnet();pe.retain_delete = True
        with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [])
        self.assertEqual(bridge.owned, ['owned']);self.assertIn('owned', pe.rows)

    def test_ambiguous_delete_preserves_inventory_no_retry(self):
        pe, _, e, bridge, f, event = self.bacnet();pe.ambiguous = True
        with self.assertRaises(TimeoutError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [])
        self.assertEqual(bridge.owned, ['owned']);self.assertEqual(len([c for c in pe.calls if c[0] == 'DELETE']), 1)

    def test_invalidation_readback_replacement_blocks_delete(self):
        pe, _, e, _, f, event = self.bacnet();pe.on_patch = lambda p, i: p.rows[i].update(name='replacement')
        with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, PIN, event, [])
        self.assertFalse(any(m == 'DELETE' for m, _ in pe.calls))

    def test_bacnet_wrong_peer_refuses(self):
        pe, _, e, _, f, event = self.bacnet()
        with self.assertRaises(ValueError):cleanup_bacnet_fleet(f, e, pe, '2'*64, event, [])
        self.assertEqual(pe.writes(), [])

    def test_mqtt_owned_cleanup_stops_before_delete_preserves_broker(self):
        pe, session = self.mqtt();result = session.cleanup()
        self.assertTrue(result['ownedSourcesAbsent']);self.assertFalse(result['brokerStopped'])
        self.assertFalse(result['retainedTopicsDeleted']);self.assertEqual(set(pe.rows), {'foreign'})
        self.assertLess(pe.calls.index(('POST', '/api/mqtt/disable')), pe.calls.index(('DELETE', '/api/sources/owned')))
        with self.assertRaises(ValueError):session.cleanup()

    def test_mqtt_shared_bridge_cannot_be_captured(self):
        pe = PE();pe.status = {'enabled': True}
        with self.assertRaises(ValueError):ExclusiveMqttCleanup(pe, PIN, 'owner', IDENTITY, MAPPINGS)
        self.assertEqual(pe.writes(), [])

    def test_mqtt_existing_source_cannot_be_adopted(self):
        pe = PE();pe.rows['old'] = config('old', 'mqtt')
        with self.assertRaises(ValueError):ExclusiveMqttCleanup(pe, PIN, 'owner', IDENTITY, MAPPINGS)

    def test_mqtt_scope_or_identity_or_mapping_change_refuses_stop(self):
        for kind in ('extra', 'changed-source', 'client', 'mapping', 'peer'):
            with self.subTest(kind=kind):
                pe, session = self.mqtt()
                if kind == 'extra':pe.rows['new'] = config('new', 'mqtt')
                if kind == 'changed-source':pe.rows['owned']['sensorId'] = 'other'
                if kind == 'client':pe.status['clientId'] = 'other'
                if kind == 'mapping':pe.mapping['mappings'][0]['topicFilter'] = '#'
                if kind == 'peer':pe.expected_peer_sha256 = '2'*64
                with self.assertRaises(ValueError):session.cleanup()
                self.assertEqual(pe.writes(), [])

    def test_mqtt_moving_counters_do_not_change_mapping(self):
        pe, session = self.mqtt();pe.mapping['mappings'][0]['counters']['received'] += 1
        self.assertTrue(session.cleanup()['ownedSourcesAbsent'])

    def test_mqtt_unknown_stop_never_retries(self):
        pe, session = self.mqtt();pe.ambiguous = True
        with self.assertRaises(TimeoutError):session.cleanup()
        count = len(pe.writes())
        with self.assertRaises(ValueError):session.cleanup()
        self.assertEqual(len(pe.writes()), count);self.assertEqual(session.state, 'STOP_INSPECT')

    def test_mqtt_reappearing_source_not_accepted(self):
        pe, session = self.mqtt();pe.reappear = True
        with self.assertRaises(ValueError):session.cleanup()

    def test_mqtt_cannot_adopt_other_bridge_between_capture_and_enrollment(self):
        pe = PE();session = ExclusiveMqttCleanup(pe, PIN, 'owner', IDENTITY, MAPPINGS)
        pe.status = dict(enabled=True, **{**IDENTITY, 'clientId': 'foreign'})
        source = config(protocol='mqtt');pe.rows['owned'] = source
        with self.assertRaises(ValueError):session.enroll([source])
        self.assertEqual(pe.writes(), [])

    def test_mqtt_concurrent_cleanup_cannot_disable_twice(self):
        pe, session = self.mqtt();barrier = threading.Barrier(2);results = []
        def run():
            barrier.wait()
            try:results.append(session.cleanup())
            except ValueError:results.append(None)
        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(timeout=2);self.assertFalse(thread.is_alive())
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(pe.calls.count(('POST', '/api/mqtt/disable')), 1)


if __name__ == '__main__':unittest.main()
