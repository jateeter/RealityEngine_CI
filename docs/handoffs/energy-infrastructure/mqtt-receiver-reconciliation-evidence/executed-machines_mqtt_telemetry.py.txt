"""Pure BACnet collector -> MQTT telemetry projection, with no network or control.

Input is source_control.collect()'s collector-receipt snapshot. Caller supplies
an independently authenticated collector binding. This module does not verify
TLS, publish packets, authorize operations, or persist replay state.
"""
import hashlib
import json
from decimal import Decimal, InvalidOperation, localcontext
import re
from threading import Lock


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}', value):
        raise ValueError('Unsafe identity/topic segment')
    return value


def integer(value):
    if type(value) is not int or value < 0:
        raise ValueError('Nonnegative integer required')
    return value


def number(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError('Bounded decimal string required')
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError('Invalid number') from exc
    if not result.is_finite() or abs(result) > Decimal('1e12'):
        raise ValueError('Nonfinite/unbounded value')
    return result


class TelemetryProjector:
    def __init__(self, manifest, *, owner, session, collector_epoch):
        if manifest['syntheticOnly'] is not True or manifest['domainAdmission'] is not False:
            raise ValueError('Synthetic manifest required')
        self.owner, self.session, self.epoch = map(identifier, (owner, session, collector_epoch))
        self.ttl = integer(manifest['ttlMs'])
        if not 0 < self.ttl <= 5000:
            raise ValueError('Cannot widen Source TTL')
        self.run_id = identifier(manifest['runId'])
        self.mapping_digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        self.points = [dict(p, deviceInstance=d['deviceInstance']) for d in manifest['devices'] for p in d['points']]
        self.sources = {identifier(p['sourceId']) for p in self.points}
        if len(self.sources) != len(self.points) or not self.points:
            raise ValueError('Duplicate or empty source mapping')
        for p in self.points:
            identifier(p['assetId']); identifier(p['property'])
            integer(p['deviceInstance']); integer(p['instance']); integer(p['offset'])
            number(p['scale']); number(p['bias'])
            if not isinstance(p['unit'], str) or not p['unit']:
                raise ValueError('Unit required')
        self.sequence = -1
        self.received = -1
        self.lock = Lock()

    def project(self, snapshot, *, now_ms, retained=False):
        # Validate the entire batch before changing replay state or returning rows.
        with self.lock, localcontext() as ctx:
            ctx.prec = 80
            now = integer(now_ms)
            seq = integer(snapshot['sequence'])
            stamp = integer(snapshot['receivedAtMs'])
            if retained is not False:
                raise ValueError('Retained telemetry is not fresh observation')
            if snapshot['collectorEpoch'] != self.epoch or seq <= self.sequence or stamp < self.received:
                raise ValueError('Epoch/replay/time rollback refused')
            if snapshot['clockBasis'] != 'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME':
                raise ValueError('Clock semantics changed')
            if snapshot['quality'] != 'GOOD_SYNTHETIC' or snapshot['synthetic'] is not True:
                raise ValueError('Quality/synthetic provenance refused')
            if not 0 <= now - stamp < self.ttl:
                raise ValueError('Expired or future observation')
            if set(snapshot['values']) != self.sources or set(snapshot['normalizedValues']) != self.sources:
                raise ValueError('Missing/unknown Source')
            rows = []
            for point in self.points:
                source = point['sourceId']
                raw = number(snapshot['values'][source])
                normalized = number(snapshot['normalizedValues'][source])
                expected = raw * number(point['scale']) + number(point['bias'])
                if normalized != expected or not 0 <= normalized <= 1:
                    raise ValueError('Normalization mismatch/envelope exceeded')
                rows.append({'topic': f're/energy/v004/{self.owner}/{self.session}/telemetry/{source}',
                             'qos': 1, 'retain': False,
                             'payload': {'kind': 'SYNTHETIC_BACNET_OBSERVATION_NOT_ACTUATION',
                                         'owner': self.owner, 'session': self.session, 'collectorEpoch': self.epoch,
                                         'runId': self.run_id, 'mappingSHA256': self.mapping_digest, 'sequence': seq, 'sourceId': source,
                                         'assetId': point['assetId'], 'property': point['property'],
                                         'deviceInstance': point['deviceInstance'], 'objectType': 'analog-input',
                                         'objectInstance': point['instance'], 'unit': point['unit'],
                                         'value': str(raw), 'normalizedValue': str(normalized),
                                         'scale': point['scale'], 'bias': point['bias'], 'offset': point['offset'],
                                         'quality': snapshot['quality'], 'synthetic': True,
                                         'receivedAtMs': stamp, 'clockBasis': snapshot['clockBasis'],
                                         'expiresAtMs': stamp + self.ttl}})
            self.sequence, self.received = seq, stamp
            return rows


class TelemetryReceiver:
    """Bounded wire-boundary validation, with no Source writes or durable replay claim.

    The connector must independently verify TLS peer and topic ACLs. Rebinding
    after restart/epoch change requires a fresh accountable scope; replay cursors
    here are in-memory and do not authorize resuming old sessions.
    """
    def __init__(self, manifest, *, owner, session, collector_epoch):
        self.mapping = TelemetryProjector(manifest, owner=owner, session=session, collector_epoch=collector_epoch)
        self.points = {p['sourceId']: p for p in self.mapping.points}
        self.sequences = {}
        self.receipts = {}
        self.lock = Lock()

    def accept(self, topic, payload, *, now_ms, retained):
        with self.lock, localcontext() as ctx:
            ctx.prec = 80
            now = integer(now_ms)
            if retained is not False:
                raise ValueError('Retained telemetry cannot establish fresh state')
            source = payload['sourceId']
            if source not in self.points:
                raise ValueError('Unbound Source')
            p = self.points[source]
            m = self.mapping
            expected = {'kind': 'SYNTHETIC_BACNET_OBSERVATION_NOT_ACTUATION',
                        'owner': m.owner, 'session': m.session, 'collectorEpoch': m.epoch,
                        'runId': m.run_id, 'mappingSHA256': m.mapping_digest, 'sourceId': source,
                        'assetId': p['assetId'], 'property': p['property'], 'deviceInstance': p['deviceInstance'],
                        'objectType': 'analog-input', 'objectInstance': p['instance'], 'offset': p['offset'],
                        'scale': p['scale'], 'bias': p['bias'], 'unit': p['unit'],
                        'clockBasis': 'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME', 'quality': 'GOOD_SYNTHETIC',
                        'synthetic': True}
            if set(payload) != set(expected) | {'sequence','value','normalizedValue','receivedAtMs','expiresAtMs'}:
                raise ValueError('Unexpected/missing payload fields')
            for field, value in expected.items():
                if type(payload[field]) is not type(value) or payload[field] != value:
                    raise ValueError('Mapping/identity/quality mismatch: '+field)
            if topic != f're/energy/v004/{m.owner}/{m.session}/telemetry/{source}':
                raise ValueError('Topic binding mismatch')
            seq, stamp, expiry = (integer(payload[k]) for k in ('sequence','receivedAtMs','expiresAtMs'))
            if expiry != stamp + m.ttl or not stamp <= now < expiry:
                raise ValueError('Expired/future/extended observation')
            if seq <= self.sequences.get(source,-1) or stamp < self.receipts.get(source,-1):
                raise ValueError('Replay/time rollback')
            raw, normalized = number(payload['value']), number(payload['normalizedValue'])
            if raw * number(p['scale']) + number(p['bias']) != normalized or not 0 <= normalized <= 1:
                raise ValueError('Normalization mismatch')
            self.sequences[source], self.receipts[source] = seq, stamp
            return dict(payload)
