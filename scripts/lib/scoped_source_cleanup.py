"""Owned synthetic-provider cleanup, never actuation or service disposition.

The caller is the trusted original owner, not model input. PE transport must
retain its TLS peer pin. Native privileged writers remain in the trusted zone;
the Source API has no conditional-delete primitive against a hostile writer.
"""
from copy import deepcopy
import hashlib
import json
import re
import threading


def serialized(method):
    def call(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return call

STATIC = ('id', 'sensorId', 'name', 'type', 'origin', 'ttlMs', 'region')


def checksum(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def peer(pe, expected):
    if not re.fullmatch('[0-9a-f]{64}', expected) or pe.expected_peer_sha256 != expected:
        raise ValueError('Original pinned PE transport required')


def sources(pe):
    rows = pe('GET', '/api/sources')['sources']
    if not isinstance(rows, list) or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Ambiguous native Source readback')
    return {r['id']: r for r in rows}


def same(actual, expected):
    return all(k in actual and k in expected and actual[k] == expected[k] for k in STATIC)


def _remove(pe, owned, protocol):
    """Only called after the scoped producer is stopped, while its owner holds locks."""
    before = sources(pe)
    for ident, config in owned.items():
        if config['id'] != ident or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', ident):
            raise ValueError('Exact safe Source identifier required')
        if ident in before and not same(before[ident], config):
            raise ValueError('Original Source replaced or reconfigured; no mutation')
    removed = []
    for ident, config in owned.items():
        current = sources(pe).get(ident)
        if current is None:
            continue  # an observation of absence, not a deletion ACK
        if not same(current, config):
            raise ValueError('Source changed during cleanup; stop and inspect')
        inactive = pe('PATCH', '/api/sources/' + ident, {'active': False})['source']
        if not same(inactive, config) or inactive.get('active') is not False:
            raise ValueError('Owned Source invalidation unconfirmed')
        observed = sources(pe).get(ident)
        if observed is None or not same(observed, config) or observed.get('active') is not False:
            raise ValueError('Owned Source invalidation readback differs')
        pe('DELETE', '/api/sources/' + ident)
        if ident in sources(pe):
            raise ValueError('Source absence unconfirmed; no automatic retry')
        removed.append(ident)
    after = sources(pe)
    if set(after) & set(owned):
        raise ValueError('Owned Source reappeared; no cleanup success')
    unrelated = {k: v for k, v in before.items() if k not in owned}
    # Values and TTL activity of unrelated Sources may legitimately evolve.
    if any(k not in after or not same(after[k], v) for k, v in unrelated.items()):
        raise ValueError('Unrelated Source configuration changed during cleanup')
    return {'kind': 'TEST_ONLY_SCOPED_PRODUCER_CLEANUP', 'protocol': protocol,
            'ownedConfigurationSHA256': checksum(owned), 'ownedSourceIds': sorted(owned),
            'removedSourceIds': removed, 'ownedSourcesAbsent': True,
            'unrelatedConfigurationsPreserved': True, 'producerQuiesced': True,
            'commandRetried': False, 'actuationAuthorized': False,
            'serviceRetirementAuthorized': False, 'domainAdmission': False}


def cleanup_bacnet_fleet(fleet, enrollment, pe, expected_peer, stop_event, threads):
    """Original ProviderService has stopped/joined every producer and closed ingress.

    Polling/RPM collectors use no COV subscriptions; this does not claim a remote
    BACnet COV cancellation or close a shared SC hub. Retain enrollment/model data.
    """
    peer(pe, expected_peer)
    if not stop_event.is_set() or any(t.is_alive() for t in threads):
        raise ValueError('Original BACnet producer threads must all be joined')
    with fleet.lock:
        entries = enrollment.entries()
        if enrollment.peer != expected_peer:
            raise ValueError('Original enrollment PE identity differs')
        owned = {}
        for bridge in fleet.bridges.values():
            if bridge.enrollment is not enrollment:
                raise ValueError('Original durable Source enrollment required')
            for ident in bridge.owned:
                entry = entries.get(ident)
                if (ident in owned or not entry or entry['stage'] != 'CONFIRMED'
                        or entry['config']['origin'] != 'bacnet'
                        or not entry['config']['name'].endswith(':owner:' + enrollment.store.owner_id)):
                    raise ValueError('Ambiguous or unconfirmed original Source ownership')
                owned[ident] = deepcopy(entry['config'])
        # Partial creation cannot silently omit PREPARED or previously enrolled IDs.
        if set(entries) != set(owned):
            raise ValueError('Incomplete enrolled Source inventory; stop and inspect')
        result = _remove(pe, owned, 'BACNET_SC_RPM_POLLING')
        fleet.latest = None
        for bridge in fleet.bridges.values():
            bridge.latest = None
            bridge.owned.clear()
        result['ownerId'] = enrollment.store.owner_id
        result['peerSHA256'] = expected_peer
        result['covSubscriptionsUsed'] = False
        return result


class ExclusiveMqttCleanup:
    """In-memory original-owner capture for one dedicated C++ PE MQTT bridge.

    Construct BEFORE enable; enroll exact created Sources AFTER first delivery.
    Never reconstruct/adopt this capability after restart. Shared bridges refuse.
    The owner must fence other privileged bridge writers during this lifecycle.
    Broker sessions/retained topics and remote publishers are not cleanup targets.
    """
    def __init__(self, pe, expected_peer, owner_id, expected_identity, expected_mappings):
        peer(pe, expected_peer)
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}', owner_id):
            raise ValueError('Explicit original synthetic owner scope required')
        self.pe, self.expected_peer, self.owner_id = pe, expected_peer, owner_id
        self.lock = threading.RLock()
        if (set(expected_identity) != {'clientId', 'brokerHost', 'brokerPort'}
                or any(not isinstance(expected_identity[k], str) or not expected_identity[k]
                       for k in ('clientId', 'brokerHost'))
                or type(expected_identity['brokerPort']) is not int
                or not 1 <= expected_identity['brokerPort'] <= 65535):
            raise ValueError('Original planned MQTT bridge identity required')
        self.identity = deepcopy(expected_identity)
        self.mapping_configuration = _mapping_configuration(expected_mappings)
        self.state = 'CAPTURED_BEFORE_ENABLE'
        self.baseline = sources(pe)
        if pe('GET', '/api/mqtt/status') != {'enabled': False} or any(
                s.get('origin') == 'mqtt' for s in self.baseline.values()):
            raise ValueError('Dedicated initially-disabled MQTT bridge required')

    @serialized
    def enroll(self, created):
        peer(self.pe, self.expected_peer)
        if self.state != 'CAPTURED_BEFORE_ENABLE' or not created:
            raise ValueError('One original Source enrollment required')
        owned = {s['id']: deepcopy(s) for s in created}
        if len(owned) != len(created) or set(owned) & set(self.baseline):
            raise ValueError('Existing or duplicate Sources cannot be adopted')
        status = self.pe('GET', '/api/mqtt/status')
        if any(status.get(k) != v for k, v in self.identity.items()):
            raise ValueError('Created MQTT bridge differs from original owner plan')
        mapping = self.pe('GET', '/api/mqtt/mappings')
        if status.get('enabled') is not True or mapping.get('enabled') is not True:
            raise ValueError('Original running MQTT bridge required')
        current = sources(self.pe)
        if (set(current) != set(self.baseline) | set(owned)
                or any(s.get('origin') != 'mqtt' or not same(current[k], s)
                       for k, s in owned.items())
                or any(not same(current[k], s) for k, s in self.baseline.items())):
            raise ValueError('Exact original MQTT creation readback required')
        # The C++ mappings endpoint carries moving metrics: freeze configurations,
        # not counters. Its mapping definition array is the stable authority.
        if self.mapping_configuration != _mapping_configuration(mapping):
            raise ValueError('Created MQTT mappings differ from original owner plan')
        self.owned = owned
        self.state = 'ENROLLED'

    @serialized
    def cleanup(self):
        peer(self.pe, self.expected_peer)
        if self.state != 'ENROLLED':
            raise ValueError('No automatic cleanup retry or restarted-scope adoption')
        status = self.pe('GET', '/api/mqtt/status')
        if status.get('enabled') is not True or any(status.get(k) != v for k, v in self.identity.items()):
            raise ValueError('Original MQTT bridge identity changed')
        if _mapping_configuration(self.pe('GET', '/api/mqtt/mappings')) != self.mapping_configuration:
            raise ValueError('MQTT mappings changed; shared cleanup refused')
        current = sources(self.pe)
        if set(current) != set(self.baseline) | set(self.owned) or any(
                not same(current[k], v) for k, v in {**self.baseline, **self.owned}.items()):
            raise ValueError('MQTT Source scope changed; no bridge-wide stop')
        self.state = 'STOP_INSPECT'  # any ambiguous mutation blocks a repeat
        self.pe('POST', '/api/mqtt/disable')
        if self.pe('GET', '/api/mqtt/status') != {'enabled': False}:
            raise ValueError('Original MQTT producer stop unconfirmed')
        result = _remove(self.pe, self.owned, 'MQTT_EXCLUSIVE_CPP_PE_BRIDGE')
        result.update(ownerId=self.owner_id, peerSHA256=self.expected_peer,
                      bridgeIdentitySHA256=checksum(self.identity),
                      brokerStopped=False, retainedTopicsDeleted=False)
        self.state = 'COMPLETE'
        return result


def _mapping_configuration(value):
    if value.get('enabled') is not True or not isinstance(value.get('mappings'), list):
        raise ValueError('Explicit native MQTT mapping definitions required')
    # Do not strip arbitrary unknown fields: only the documented moving metrics.
    return [{k: v for k, v in row.items() if k != 'counters'} for row in value['mappings']]
