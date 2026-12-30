"""Durable synthetic MQTT inbox and separately reconciled Source delivery.

Caller supplies the existing pinned TLS PEClient and Machines validator class.
Source API and inbox are separate transactions: ambiguous writes HOLD, never retry.
No command, creation adoption, runtime restart or operating authority is inferred.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import threading
import time
import uuid

STATIC = ('id', 'sensorId', 'name', 'type', 'origin', 'ttlMs', 'region')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class DurableReceiver:
    def __init__(self, directory, manifest, receiver_class, pe, *, owner, session,
                 collector_epoch, expected_peer_sha256, create=False,
                 reconciliation_policy='fixture-invalidation'):
        self.root = Path(directory)
        if not self.root.is_absolute():
            raise ValueError('Absolute private receiver directory required')
        self.pe, self.validator = pe, receiver_class
        self.manifest = json.loads(canonical(manifest))
        self.owner, self.session, self.epoch = owner, session, collector_epoch
        self.peer = expected_peer_sha256
        self.lock = threading.RLock()
        self.file_lock = None
        self.ready = False
        validator = receiver_class(manifest, owner=owner, session=session, collector_epoch=collector_epoch)
        self.binding = {'schema': 1, 'mappingSHA256': validator.mapping.mapping_digest,
            'owner': owner, 'session': session, 'collectorEpoch': collector_epoch, 'peerSHA256': self.peer}
        if reconciliation_policy not in ('fixture-invalidation', 'native-ttl-drain', 'native-shared-source-retirement'):
            raise ValueError('Unknown Source reconciliation policy')
        self.reconciliation_policy = reconciliation_policy
        # Preserve old fixture bindings byte-for-byte; native databases cannot
        # be reopened under the weaker fixture policy (or implicitly upgraded).
        if reconciliation_policy != 'fixture-invalidation':
            self.binding['reconciliationPolicy'] = reconciliation_policy
        if (not isinstance(self.peer, str) or len(self.peer) != 64
                or any(c not in '0123456789abcdef' for c in self.peer)):
            raise ValueError('Exact pinned Source endpoint required')
        if create:
            self.root.mkdir(mode=0o700)
        if self.root.is_symlink() or not self.root.is_dir() or self.root.stat().st_mode & 0o777 != 0o700:
            raise ValueError('Private existing receiver directory required')
        try:
            fd = os.open(self.root/'owner.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            self.file_lock = os.fdopen(fd, 'a+')
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.path = self.root/'receiver.sqlite'
            if self.path.is_symlink() or (create and self.path.exists()) or (not create and not self.path.is_file()):
                raise ValueError('Original receiver database required; no implicit replacement')
            if create:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                os.close(fd)
                with self.db() as db:
                    db.execute('CREATE TABLE meta(id INTEGER PRIMARY KEY CHECK(id=1), binding TEXT NOT NULL, phase TEXT NOT NULL, enrollment_sha TEXT)')
                    db.execute('INSERT INTO meta VALUES(1,?,?,NULL)', (canonical(self.binding), 'HOLD'))
                    db.execute("CREATE TABLE sources(id TEXT PRIMARY KEY, config TEXT NOT NULL, stage TEXT NOT NULL CHECK(stage IN ('NEW','PREPARED','CONFIRMED')))")
                    db.execute('CREATE TABLE cursors(id TEXT PRIMARY KEY, sequence INTEGER NOT NULL, stamp INTEGER NOT NULL)')
                    db.execute('CREATE TABLE inbox(id TEXT PRIMARY KEY, source TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT)')
                    db.execute('CREATE TABLE reconciliations(id TEXT PRIMARY KEY, receipt TEXT NOT NULL)')
                    enrollment = uuid.uuid4().hex
                    for p in validator.mapping.points:
                        source = {'id': p['sourceId'], 'sensorId': p['sourceId'],
                            'name': f'mqtt:{owner}:enrollment:{enrollment}:{p["sourceId"]}',
                            'type': 'sensor', 'origin': 'mqtt', 'ttlMs': manifest['ttlMs'],
                            'region': {'offset': p['offset'], 'length': 1}, 'active': False}
                        db.execute('INSERT INTO sources VALUES(?,?,?)', (source['id'], canonical(source), 'NEW'))
                    configs = {i: json.loads(raw) for i, raw in db.execute('SELECT id,config FROM sources')}
                    db.execute('UPDATE meta SET enrollment_sha=?', (digest(configs),))
            with self.db() as db:
                self.check(db)
                db.execute("UPDATE meta SET phase='HOLD'")
        except BaseException:
            self.close()
            raise

    @contextmanager
    def db(self):
        if self.file_lock is None or self.file_lock.closed:
            raise ValueError('Receiver is closed')
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError('Original receiver database unavailable')
        connection = sqlite3.connect(self.path.as_uri()+'?mode=rw', uri=True, timeout=5)
        try:
            connection.execute('PRAGMA synchronous=FULL')
            connection.execute('BEGIN IMMEDIATE')
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def close(self):
        self.ready = False
        if self.file_lock is not None:
            self.file_lock.close()
            self.file_lock = None

    def check(self, db):
        if db.execute('SELECT binding FROM meta WHERE id=1').fetchone() != (canonical(self.binding),):
            raise ValueError('Original receiver/mapping/session/epoch/endpoint binding differs')
        if getattr(self.pe, 'expected_peer_sha256', None) != self.peer:
            raise ValueError('Pinned Source transport changed')

    def configs(self, db):
        result = {ident: (json.loads(raw), stage) for ident, raw, stage in db.execute('SELECT id,config,stage FROM sources')}
        if db.execute('SELECT enrollment_sha FROM meta').fetchone() != (digest({i: row[0] for i, row in result.items()}),):
            raise ValueError('Original Source configuration checksum differs')
        expected = self.validator(self.manifest, owner=self.owner, session=self.session, collector_epoch=self.epoch).points
        if set(result) != set(expected):
            raise ValueError('Enrollment inventory differs')
        for ident, (config, _) in result.items():
            p = expected[ident]
            if config['id'] != ident or config['sensorId'] != ident or config['origin'] != 'mqtt' or config['type'] != 'sensor' or config['ttlMs'] != self.manifest['ttlMs'] or config['region'] != {'offset': p['offset'], 'length': 1}:
                raise ValueError('Enrollment configuration differs')
        return result

    def snapshot(self):
        rows = self.pe('GET', '/api/sources')['sources']
        if not isinstance(rows, list) or len({r['id'] for r in rows}) != len(rows):
            raise ValueError('Ambiguous Source inventory')
        return {r['id']: r for r in rows}

    @staticmethod
    def same(actual, expected):
        return actual is not None and all(type(actual.get(k)) is type(expected[k]) and actual[k] == expected[k] for k in STATIC)

    def provision(self):
        """Explicit first enrollment only; ambiguous creation is never adopted."""
        with self.lock, self.db() as db:
            self.check(db)
            configs = self.configs(db)
            if any(stage != 'NEW' for _, stage in configs.values()):
                raise ValueError('Provisioning cannot be retried or adopt existing Sources')
            existing = self.snapshot()
            cells = {p['region']['offset'] for p, _ in configs.values()}
            occupied = {i for x in existing.values() for i in range(x['region']['offset'], x['region']['offset']+x['region']['length'])}
            if cells & occupied or set(existing) & set(configs):
                raise ValueError('Existing Source identity or cells cannot be adopted')
            # Reserve all attempts before touching the separate Source store.
            db.execute("UPDATE sources SET stage='PREPARED'")
        for ident, (config, _) in configs.items():
            actual = self.pe('POST', '/api/sources', config)['source']
            observed = self.snapshot().get(ident)
            if not self.same(actual, config) or not self.same(observed, config) or actual.get('active') is not False or observed.get('active') is not False:
                raise ValueError('Source creation/readback unconfirmed; HOLD')
            with self.db() as db:
                self.check(db)
                db.execute("UPDATE sources SET stage='CONFIRMED' WHERE id=?", (ident,))

    def reconcile(self, checkpoint=lambda _: None):
        if self.reconciliation_policy != 'fixture-invalidation':
            self.ready = False
            with self.db() as db:
                self.check(db)
                db.execute("UPDATE meta SET phase='HOLD'")
            raise ValueError('Native Source lease-drain reconciliation required; HOLD')
        return self._reconcile(checkpoint=checkpoint)

    def reconcile_native(self, *, producer_quiesced, now_ms, clock_uncertainty_ms,
                         exclusive_pe=False, checkpoint=lambda _: None):
        """Same-host native PE lease drain; caller must stop its producer first.

        `now_ms` is a callable reading the PE's wall-clock domain, not the MQTT
        observation clock. Its declared uncertainty is subtracted conservatively.
        Remote clocks without a justified bound are outside this integration.
        Requires ownership of the entire PE run state: resetting its persistent
        assembly is necessary because deactivation alone can retain old cells.
        Shared PEs are refused. No sensor write, Source recreation, RE push or
        operating-authority regrant occurs.
        """
        def drained(rows, configs):
            if self.reconciliation_policy == 'native-shared-source-retirement':
                raise ValueError('Shared-PE binding cannot reset PE run state; HOLD')
            if exclusive_pe is not True or set(rows) != set(configs):
                raise ValueError('Exclusive owned PE and exact Source inventory required; HOLD')
            if producer_quiesced is not True or not callable(now_ms):
                raise ValueError('Quiesced producer and same-host clock required; HOLD')
            if type(clock_uncertainty_ms) is not int or clock_uncertainty_ms < 0:
                raise ValueError('Nonnegative clock uncertainty required; HOLD')
            now = now_ms()
            if type(now) is not int or now < 0:
                raise ValueError('Invalid native wall clock; HOLD')
            for ident, (cfg, _) in configs.items():
                row = rows.get(ident)
                if not self.same(row, cfg):
                    raise ValueError('Original native Source missing or replaced; HOLD')
                stamp, value, ttl = row.get('lastUpdated'), row.get('lastValue'), cfg['ttlMs']
                if stamp is None and (value is None or value == []):
                    continue
                if (type(stamp) not in (int, float) or not math.isfinite(stamp)
                        or stamp < 0 or not isinstance(value, list)
                        or type(ttl) is not int or ttl <= 0
                        or not now - clock_uncertainty_ms > stamp + ttl):
                    raise ValueError('Native Source lease not provably expired; HOLD')
            return {'wallClockMs': now, 'clockUncertaintyMs': clock_uncertainty_ms,
                    'strictlyExpiredAtLowerClockBound': True}

        def reset_owned(configs):
            before = self.pe('GET', '/api/state')
            if before.get('auto', {}).get('running') is not False:
                raise ValueError('Owned PE auto-push must be quiesced; HOLD')
            ack = self.pe('POST', '/api/reset', {})
            after = self.pe('GET', '/api/state')
            vector = after.get('assembledVector')
            if (ack.get('success') is not True or after.get('globalStep') != 0
                    or after.get('lastPush') is not None
                    or after.get('auto', {}).get('running') is not False
                    or not isinstance(vector, list)
                    or any(cfg['region']['offset'] >= len(vector)
                           or vector[cfg['region']['offset']] != 0 for cfg, _ in configs.values())):
                raise ValueError('Owned PE reset/composition readback differs; HOLD')
            return {'resetAckSHA256': digest(ack), 'stateReadbackSHA256': digest(after),
                    'ownedCellsZero': True, 'lastPushCleared': True}

        return self._reconcile(checkpoint=checkpoint, native_guard=drained,
                               native_reset=reset_owned)

    def reconcile_shared(self, *, producer_quiesced, now_ms, clock_uncertainty_ms,
                         checkpoint=lambda _: None):
        """Scoped native CAS retirement; never reset, push, or adopt a shared PE.

        The PE must implement reconcileExpired v1 under its ingress/state lock.
        Native clocks enforce expiry again; source-write/receipt uncertainty
        remains a separate transaction and cannot authorize replay or actuation.
        """
        acknowledgements = {}

        def drained(rows, configs):
            if self.reconciliation_policy != 'native-shared-source-retirement':
                raise ValueError('Original shared-PE policy binding required; HOLD')
            if producer_quiesced is not True or not callable(now_ms):
                raise ValueError('Quiesced owned producer and clock required; HOLD')
            if type(clock_uncertainty_ms) is not int or clock_uncertainty_ms < 0:
                raise ValueError('Nonnegative clock uncertainty required; HOLD')
            now = now_ms()
            if type(now) is not int or now < 0:
                raise ValueError('Invalid wall clock; HOLD')
            for ident, (cfg, _) in configs.items():
                row = rows.get(ident)
                if not self.same(row, cfg):
                    raise ValueError('Original owned Source missing or replaced; HOLD')
                stamp, value, ttl = row.get('lastUpdated'), row.get('lastValue'), cfg['ttlMs']
                if not (stamp is None and (value is None or value == [])):
                    if (type(stamp) not in (int, float) or not math.isfinite(stamp) or stamp < 0
                            or not isinstance(value, list) or type(ttl) is not int or ttl <= 0
                            or not now-clock_uncertainty_ms > stamp+ttl):
                        raise ValueError('Owned Source lease not provably expired; HOLD')
                offset, length = cfg['region']['offset'], cfg['region']['length']
                for other_id, other in rows.items():
                    if other_id == ident:
                        continue
                    region = other['region']
                    if (other.get('sensorId') == cfg['sensorId']
                            or region['length'] > 0 and region['offset'] < offset+length and offset < region['offset']+region['length']):
                        raise ValueError('Shared sensor identity or Source region conflict; HOLD')
            return {'wallClockMs': now, 'clockUncertaintyMs': clock_uncertainty_ms,
                    'strictlyExpiredAtLowerClockBound': True,
                    'scope': 'SOURCE_REGION', 'foreignSourceCount': len(set(rows)-set(configs))}

        def retire(ident, cfg, fresh):
            keys = STATIC + ('lastUpdated', 'lastValue')
            if any(key not in fresh[ident] for key in keys):
                raise ValueError('Native observation snapshot incomplete; HOLD')
            expected = {key: fresh[ident][key] for key in keys}
            reply = self.pe('PATCH', '/api/sources/'+ident, {'reconcileExpired': expected})
            if reply.get('reconciliation') != {'version': 1, 'scope': 'SOURCE_REGION',
                                               'cacheFence': True, 'sensorWritesReplayed': 0}:
                raise ValueError('Native scoped retirement unsupported or unconfirmed; HOLD')
            acknowledgements[ident] = digest(reply)
            checkpoint('after-scoped-retirement')
            return reply['source']

        def verify_owned_cells(configs):
            state = self.pe('GET', '/api/state')
            rows = state.get('sources')
            if (not isinstance(rows, list) or any(not isinstance(r, dict) or not isinstance(r.get('id'), str) for r in rows)
                    or len({r['id'] for r in rows}) != len(rows)):
                raise ValueError('Native state Source inventory unavailable or ambiguous; HOLD')
            observed = {r['id']: r for r in rows}
            lease_proof = drained(observed, configs)
            if any(not self.same(observed.get(i), cfg) or observed[i].get('active') is not False
                   for i, (cfg, _) in configs.items()):
                raise ValueError('Native state original Source readback differs; HOLD')
            vector = state.get('assembledVector')
            if not isinstance(vector, list):
                raise ValueError('Native owned-cell readback unavailable; HOLD')
            for cfg, _ in configs.values():
                region = cfg['region']
                for cell in range(region['offset'], region['offset']+region['length']):
                    if cell >= len(vector) or type(vector[cell]) not in (int, float) or vector[cell] != 0:
                        raise ValueError('Native owned-cell readback not zero; HOLD')
            return {'stateReadbackSHA256': digest(state), 'ownedCellsZero': True,
                    'ownedSourcesInactive': True, 'sameSnapshotSourcesAndCells': True,
                    'nativeLeaseProof': lease_proof}

        retire.acknowledgements = acknowledgements
        return self._reconcile(checkpoint=checkpoint, native_guard=drained, native_retire=retire,
                               native_verify=verify_owned_cells)

    def _reconcile(self, checkpoint=lambda _: None, native_guard=None, native_reset=None, native_retire=None,
                   native_verify=None):
        """Accountable caller invokes explicitly after quiescing its producer.

        No old sensor write is repeated. Missing/unconfirmed/replaced Sources keep
        HOLD and require a new enrollment or external accountable disposition.
        """
        with self.lock:
            self.ready = False
            with self.db() as db:
                self.check(db)
                db.execute("UPDATE meta SET phase='HOLD'")
                configs = self.configs(db)
            current = self.snapshot()
            if any(stage != 'CONFIRMED' or not self.same(current.get(ident), cfg)
                   for ident, (cfg, stage) in configs.items()):
                raise ValueError('Missing, unconfirmed or foreign Source; no mutation or regrant')
            if native_guard:
                native_guard(current, configs)
            # Recheck each configuration immediately before its limited mutation.
            for ident, (cfg, _) in configs.items():
                fresh = self.snapshot()
                if native_guard:
                    native_guard(fresh, configs)
                if not self.same(fresh.get(ident), cfg):
                    raise ValueError('Source changed during reconciliation; HOLD')
                actual = (native_retire(ident, cfg, fresh) if native_retire else
                          self.pe('PATCH', '/api/sources/'+ident, {'active': False})['source'])
                if not self.same(actual, cfg) or actual.get('active') is not False:
                    raise ValueError('Source invalidation ACK differs; HOLD')
            reset_proof = None
            if native_reset:
                native_guard(self.snapshot(), configs)
                # No replay/zero injection and no RE step. Reset is safe only
                # under the explicit exclusive-PE ownership precondition.
                reset_proof = native_reset(configs)
            observed = self.snapshot()
            native_proof = None
            if native_guard:
                native_proof = native_guard(observed, configs)
            if any(not self.same(observed.get(i), cfg) or observed[i].get('active') is not False for i, (cfg, _) in configs.items()):
                raise ValueError('Source invalidation readback differs; HOLD')
            scoped_readback = native_verify(configs) if native_verify else None
            with self.db() as db:
                self.check(db)
                pending = [r[0] for r in db.execute("SELECT id FROM inbox WHERE status='PREPARED' ORDER BY id")]
                receipt = {'kind': 'SYNTHETIC_MQTT_RECEIVER_RECONCILIATION',
                    'reconciliationId': uuid.uuid4().hex, 'bindingSHA256': digest(self.binding),
                    'quarantinedIntents': len(pending), 'quarantinedIntentIds': pending,
                    'sourceReadbackSHA256': digest({i: observed[i] for i in configs}),
                    'ownedSourcesInactive': True, 'sensorWritesReplayed': 0,
                    'actuationAuthorized': False, 'domainAdmission': False}
                if native_guard:
                    receipt.update(nativeLeaseDrainVerified=True,
                                   producerQuiescedRequired=True,
                                   clockBasis='BOUNDED_SAME_HOST_PE_WALL_CLOCK',
                                   nativeLeaseProof=native_proof,
                                   nativeResetProof=reset_proof,
                                   ownedPECompositionReset=bool(native_reset),
                                   resetScope='EXCLUSIVE_OWNED_PE_RUN_STATE' if native_reset else 'SOURCE_REGION')
                if native_retire:
                    receipt.update(sharedPEScopedRetirement=True, cacheFenceVerified=True,
                                   globalResetIssued=False, rePushIssued=False,
                                   scopedRetirementAckSHA256=digest(native_retire.acknowledgements),
                                   scopedReadback=scoped_readback)
                db.execute("UPDATE inbox SET status='QUARANTINED' WHERE status='PREPARED'")
                db.execute('INSERT INTO reconciliations VALUES(?,?)', (receipt['reconciliationId'], canonical(receipt)))
                db.execute("UPDATE meta SET phase='READY'")
            checkpoint('after-reconciliation-commit')
            self.ready = True
            return receipt

    def hold(self):
        """Explicit supervisor fence; never restores authority or mutates a Source."""
        with self.lock:
            self.ready = False
            with self.db() as db:
                self.check(db)
                db.execute("UPDATE meta SET phase='HOLD'")

    def inspect(self):
        with self.lock, self.db() as db:
            self.check(db)
            return {'phase': db.execute('SELECT phase FROM meta').fetchone()[0],
                'cursors': {i: {'sequence': seq, 'stamp': stamp} for i, seq, stamp in db.execute('SELECT * FROM cursors')},
                'intents': [{'id': i, 'status': s, 'receipt': json.loads(r) if r else None} for i, s, r in db.execute('SELECT id,status,receipt FROM inbox ORDER BY rowid')],
                'reconciliations': [json.loads(r) for r, in db.execute('SELECT receipt FROM reconciliations ORDER BY rowid')]}

    def accept(self, topic, payload, *, now_ms, retained, checkpoint=lambda _: None):
        with self.lock:
            started = time.monotonic()
            if not self.ready:
                raise ValueError('Explicit restart reconciliation required; HOLD')
            with self.db() as db:
                self.check(db)
                if db.execute('SELECT phase FROM meta').fetchone() != ('READY',):
                    raise ValueError('Receiver is on HOLD')
                receiver = self.validator(self.manifest, owner=self.owner, session=self.session, collector_epoch=self.epoch)
                for ident, seq, stamp in db.execute('SELECT * FROM cursors'):
                    receiver.sequences[ident], receiver.receipts[ident] = seq, stamp
                row = receiver.accept(topic, payload, now_ms=now_ms, retained=retained)
                source = row['sourceId']
                cfg, stage = self.configs(db)[source]
                if stage != 'CONFIRMED':
                    raise ValueError('Original Source enrollment is unconfirmed')
                intent = digest({'binding': self.binding, 'topic': topic, 'payload': row})
                db.execute('INSERT INTO inbox VALUES(?,?,?,?,NULL)', (intent, source, canonical(row), 'PREPARED'))
                db.execute('INSERT OR REPLACE INTO cursors VALUES(?,?,?)', (source, row['sequence'], row['receivedAtMs']))
            try:
                checkpoint('after-intent')
                if not self.same(self.snapshot().get(source), cfg):
                    raise ValueError('Original Source changed before delivery')
                if now_ms + int((time.monotonic()-started)*1000) >= row['expiresAtMs']:
                    raise ValueError('Observation expired before Source write; HOLD')
                checkpoint('before-source-write')
                value = [float(row['normalizedValue'])]
                self.pe('POST', '/api/sensors/'+source, {'values': value})
                checkpoint('after-source-write')
                actual = self.snapshot().get(source)
                if not self.same(actual, cfg) or actual.get('active') is not True or actual.get('lastValue') != value:
                    raise ValueError('Source readback differs')
                if now_ms + int((time.monotonic()-started)*1000) >= row['expiresAtMs']:
                    raise ValueError('Observation expired before readback completion; HOLD')
                checkpoint('after-source-readback')
                receipt = {'kind': 'SYNTHETIC_MQTT_SOURCE_DELIVERY_READBACK', 'intentId': intent,
                    'bindingSHA256': digest(self.binding), 'sourceId': source, 'sequence': row['sequence'],
                    'payloadSHA256': digest(row), 'normalizedValue': row['normalizedValue'],
                    'actuationAuthorized': False, 'domainAdmission': False}
                with self.db() as db:
                    self.check(db)
                    db.execute("UPDATE inbox SET status='COMMITTED',receipt=? WHERE id=? AND status='PREPARED'", (canonical(receipt), intent))
                checkpoint('after-receipt-commit')
                return receipt
            except BaseException:
                self.ready = False
                with self.db() as db:
                    self.check(db)
                    db.execute("UPDATE meta SET phase='HOLD'")
                raise
