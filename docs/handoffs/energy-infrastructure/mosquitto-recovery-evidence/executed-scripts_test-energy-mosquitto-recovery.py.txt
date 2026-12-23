#!/usr/bin/env python3
"""Owned MQTT persistence/crash fixture; PUBACK is never a durability receipt.

Uses cached pinned images only. No production config, Sources or host-loss claim.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE_PATH = Path(__file__).with_name('test-energy-mqtt-tls.py')
spec = importlib.util.spec_from_file_location('mqtt_recovery_base', BASE_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


def require_owned(info, owner):
    if info.get('Config', {}).get('Labels', {}).get(base.LABEL) != owner:
        raise ValueError('Refusing foreign broker lifecycle change')


class Fixture(base.Fixture):
    def save(self, error=None):
        super().save(error)
        p = self.directory/'summary.json'
        value = json.loads(p.read_text())
        value.update(kind='OWNED_SYNTHETIC_MQTT_PERSISTENCE_PROCESS_CRASH_EVIDENCE',
            baseHarnessSHA256=value['sourceSHA256'],
            sourceSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            persistencePolicy='Explicit SIGUSR1 checkpoint and graceful shutdown; autosave_interval=0',
            pubackIsDurableCommit=False, hostPowerLossQualified=False,
            productionPersistenceQualified=False, receiverRestartRecoveryQualified=False)
        p.write_text(json.dumps(value, indent=2)+'\n')

    def owned(self):
        info = json.loads(base.run(['docker', 'inspect', self.broker]).stdout)[0]
        require_owned(info, self.ident)
        return info

    def setup(self):
        super().setup()
        shutil.copyfile(Path(__file__), self.directory/'executed-recovery-runner.py')
        self.state = self.directory/'state'
        self.state.mkdir(mode=0o700)
        config = self.directory/'config/mosquitto.conf'
        text = config.read_text()
        if text.count('persistence false') != 1:
            raise ValueError('Expected explicit nonpersistent base fixture')
        config.write_text(text.replace('persistence false', 'persistence true\npersistence_location /state/\npersistence_file mosquitto.db\nautosave_interval 0'))
        self.owned()
        self.command('replace-owned-ephemeral-broker', ['docker', 'rm', '-f', self.broker])
        args = self.base_container(self.broker, 'mqtt-broker')
        args += ['--network-alias', 'mqtt-fixture', '--mount',
            f'type=bind,src={self.directory}/config,dst=/config,readonly', '--mount',
            f'type=bind,src={self.state},dst=/state', '-d', base.IMAGE,
            'mosquitto', '-c', '/config/mosquitto.conf']
        self.command('persistent-broker-start', args)
        self.ready()
        self.check('PRIVATE_TASK_STATE_DIRECTORY', self.state.stat().st_mode & 0o777 == 0o700)

    def ready(self):
        started = self.owned()['State']['StartedAt']
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            logs = base.run(['docker', 'logs', '--since', started, self.broker], check=False)
            if 'running' in logs.stdout+logs.stderr:
                return
            if not self.owned()['State']['Running']:
                raise RuntimeError('Owned broker exited during readiness')
            time.sleep(.1)
        raise TimeoutError('Persistent broker readiness')

    def checkpoint(self, name):
        path = self.state/'mosquitto.db'
        previous = path.stat().st_mtime_ns if path.exists() else None
        self.owned()
        self.command(name+'-signal', ['docker', 'kill', '--signal', 'USR1', self.broker])
        deadline = time.monotonic()+10
        while time.monotonic() < deadline:
            if path.exists() and path.stat().st_size > 0 and path.stat().st_mtime_ns != previous:
                # A completed checkpoint is evidenced by the temporary-file rename
                # and subsequent independent restart/readback, not this hash alone.
                size = path.stat().st_size
                if size > 16*1024*1024:
                    raise ValueError('Fixture persistence budget exceeded')
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.check(name+'_CHECKPOINT_FILE', True, {'bytes': size, 'sha256': digest})
                return
            time.sleep(.1)
        raise TimeoutError('Owned persistence checkpoint')

    def restart(self, name, crash=True):
        self.owned()
        self.command(name+'-stop', ['docker', 'kill', '--signal', 'KILL', self.broker] if crash
            else ['docker', 'stop', '--time', '10', self.broker])
        info = self.owned()
        if crash:
            self.check(name+'_PROCESS_KILLED', info['State']['ExitCode'] == 137)
        else:
            self.check(name+'_GRACEFUL_EXIT', info['State']['ExitCode'] == 0)
        self.command(name+'-start', ['docker', 'start', self.broker])
        self.ready()

    def publish(self, name, body, retain=False, extra=()):
        result = self.command(name, self.client('producer', 'mosquitto_pub',
            ['-t', self.topic, '-m', json.dumps(body), '-q', '1', *(['-r'] if retain else []), *extra], name))
        self.check(name+'_QOS1_CLIENT_SUCCESS', result.returncode == 0)

    def read(self, name, *, session_id=None, expect_none=False):
        args = ['-t', self.topic, '-q', '1', '-C', '1', '-W', '2' if expect_none else '6', '-F', '%r %p']
        if session_id is not None:
            args += ['-c', '-x', '300']
        command = self.client('consumer', 'mosquitto_sub', args, name)
        if session_id is not None:
            command[command.index('-i')+1] = session_id
        result = self.command(name, command, check=False)
        if expect_none:
            self.check(name+'_ABSENT', result.returncode == 27 and not result.stdout.strip()
                and 'Timed out' in result.stderr)
            return None
        if result.returncode != 0:
            raise RuntimeError('Recovery readback failed: '+name)
        lines = result.stdout.splitlines()
        if len(lines) != 1:
            raise ValueError('Unexpected recovery delivery count')
        flag, body = lines[0].split(' ', 1)
        if flag not in ('0', '1'):
            raise ValueError('Retained metadata unavailable')
        return json.loads(body), flag == '1'

    def establish_session(self, name):
        args = self.client('consumer', 'mosquitto_sub',
            ['-t', self.topic, '-q', '1', '-c', '-x', '300', '-W', '20'], name)
        with (self.directory/(name+'.stdout')).open('w') as out, (self.directory/(name+'.stderr')).open('w') as err:
            child = subprocess.Popen(args, stdout=out, stderr=err, text=True)
            try:
                deadline = time.monotonic()+10
                while time.monotonic() < deadline:
                    logs = base.run(['docker', 'logs', self.broker], check=False).stdout
                    if f'Sending SUBACK to {name}' in logs:
                        break
                    if child.poll() is not None:
                        raise RuntimeError('Persistent subscriber exited before SUBACK')
                    time.sleep(.1)
                else:
                    raise TimeoutError('Persistent subscription SUBACK')
                cname = self.ident+'-'+name
                require_owned(json.loads(base.run(['docker', 'inspect', cname]).stdout)[0], self.ident)
                self.command('disconnect-'+name, ['docker', 'stop', '--time', '2', cname])
                child.wait(timeout=8)
                self.check('OFFLINE_SESSION_SUBACK_OBSERVED', True)
            finally:
                # Stop only this labeled fixture client, even on a failed setup.
                if child.poll() is None:
                    cname = self.ident+'-'+name
                    result = base.run(['docker', 'inspect', cname], check=False)
                    if result.returncode == 0:
                        require_owned(json.loads(result.stdout)[0], self.ident)
                        base.run(['docker', 'stop', '--time', '2', cname])
                    child.wait(timeout=8)

    def tests(self):
        super().tests()
        checkpointed = {'kind': 'SYNTHETIC_PERSISTENCE_ONLY', 'sequence': 1, 'value': 'A'}
        self.publish('retained-A', checkpointed, retain=True)
        self.checkpoint('RETAINED_A')
        self.restart('checkpoint-crash')
        row, flag = self.read('retained-after-crash')
        self.check('CHECKPOINTED_RETAINED_RESTORED', row == checkpointed and flag)
        from mqtt_telemetry import TelemetryReceiver
        receiver = TelemetryReceiver(self.projector_manifest(), owner=self.ident, session='session-1', collector_epoch='epoch-1')
        try:
            receiver.accept(self.topic, row, now_ms=int(time.time()*1000), retained=flag)
        except ValueError as exc:
            refused = 'Retained telemetry' in str(exc)
        else:
            refused = False
        self.check('RECOVERED_RETAINED_CANNOT_GRANT_FRESH_STATE', refused and not receiver.sequences)
        self.publish('retained-uncheckpointed-B', {**checkpointed, 'value': 'B'}, retain=True)
        self.restart('before-checkpoint-crash')
        row, flag = self.read('retained-after-uncheckpointed-crash')
        self.check('PUBACK_NOT_A_DURABILITY_RECEIPT', row == checkpointed and flag)
        graceful = {**checkpointed, 'value': 'C'}
        self.publish('retained-graceful-C', graceful, retain=True)
        self.restart('graceful', crash=False)
        row, flag = self.read('retained-after-graceful')
        self.check('GRACEFUL_SHUTDOWN_SAVES_RETAINED', row == graceful and flag)
        self.command('clear-owned-retained-persistent', self.client('producer', 'mosquitto_pub',
            ['-t', self.topic, '-n', '-r', '-q', '1'], 'clear-persistent'))
        self.checkpoint('RETAINED_DELETE')
        self.restart('delete-checkpoint-crash')
        self.read('retained-deletion-survives-crash', expect_none=True)
        session = 'durable-session'
        self.establish_session(session)
        queued = {'kind': 'SYNTHETIC_OFFLINE_QUEUE_ONLY', 'sequence': 2}
        self.publish('offline-queued', queued)
        self.checkpoint('OFFLINE_QUEUE')
        self.restart('offline-queue-crash')
        row, flag = self.read('offline-restored', session_id=session)
        self.check('CHECKPOINTED_SESSION_AND_QUEUE_RESTORED', row == queued and not flag)
        self.read('offline-drained', session_id=session, expect_none=True)
        self.publish('offline-expiring', {'kind': 'SYNTHETIC_EXPIRED_QUEUE_ONLY'},
            extra=['-D', 'PUBLISH', 'message-expiry-interval', '1'])
        self.checkpoint('EXPIRING_QUEUE')
        time.sleep(2)
        self.restart('expired-queue-crash')
        self.read('offline-expired', session_id=session, expect_none=True)
        self.check('RECOVERY_HAS_NO_SOURCE_OR_COMMAND_AUTHORITY', not receiver.sequences)
        name = 'commands-denied-after-recovery'
        result = self.command(name, self.client('producer', 'mosquitto_pub',
            ['-t', self.topic.replace('/telemetry/', '/commands/'), '-m', '{}', '-q', '1'], name), check=False)
        logs = base.run(['docker', 'logs', self.broker], check=False).stdout
        self.check('RECOVERY_PRESERVES_COMMAND_DENIAL', 'authoriz' in result.stderr.lower()
            and f'Sending PUBACK to {name} (m1, rc135)' in logs)
        name = 'revoked-after-recovery'
        previous = len(logs)
        result = self.command(name, self.client('revoked', 'mosquitto_pub',
            ['-t', self.topic, '-m', '{}', '-q', '1'], name), check=False)
        logs = base.run(['docker', 'logs', self.broker], check=False).stdout[previous:]
        self.check('RECOVERY_PRESERVES_CERTIFICATE_REVOCATION', result.returncode != 0
            and 'certificate verify failed' in logs.lower() and f'as {name} ' not in logs)
        fresh = copy.deepcopy(json.loads(self.payload))
        stamp = int(time.time()*1000)
        fresh.update(sequence=900, receivedAtMs=stamp, expiresAtMs=stamp+5000)
        row, flag = self.exchange('fresh-after-durable-recovery', fresh)[0]
        accepted = receiver.accept(self.topic, row, now_ms=int(time.time()*1000), retained=flag)
        self.check('NEW_FRESH_OBSERVATION_AFTER_RECOVERY', accepted['sequence'] == 900
            and accepted['kind'] == 'SYNTHETIC_BACNET_OBSERVATION_NOT_ACTUATION')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', required=True, type=Path)
    parser.add_argument('--machines', required=True, type=Path)
    args = parser.parse_args()
    if args.run_dir.is_symlink() or args.run_dir.exists():
        parser.error('Fresh nonexistent run directory required')
    parent = args.run_dir.parent
    if not parent.is_dir() or shutil.disk_usage(parent).free < 4*2**30:
        parser.error('Existing parent and approved 4 GiB free disk floor required')
    binding = json.loads((base.ROOT/'config/energy-mosquitto-image.json').read_text())
    if base.IMAGE != binding['image']:
        parser.error('Exact qualified published ENERGY_MQTT_IMAGE required')
    fixture = Fixture(args.run_dir, args.machines)
    error = None
    try:
        fixture.setup()
        fixture.tests()
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        try:
            fixture.cleanup()
        except Exception as exc:
            error = (error+'; ' if error else '')+'cleanup: '+str(exc)
        fixture.save(error)
    print(json.dumps({'result': 'FAIL' if error else 'PASS', 'checks': len(fixture.results), 'error': error}))
    return 1 if error else 0


if __name__ == '__main__':
    raise SystemExit(main())
