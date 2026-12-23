"""Process-isolated synthetic qualification driver, not a production daemon."""
import argparse
import json
import os
from pathlib import Path
import signal
import ssl
import sys
import time
from bacnet_source_client import PEClient
from energy_mqtt_receiver import DurableReceiver
from re_tls_server import ensure_profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spec', required=True, type=Path)
    parser.add_argument('--request', required=True, type=Path)
    args = parser.parse_args()
    s, request = json.loads(args.spec.read_text()), json.loads(args.request.read_text())
    ensure_profile(__file__, s['cert'])
    sys.path.insert(0, str(Path(s['machines'])/'scripts/energy_v004'))
    from mqtt_telemetry import TelemetryReceiver
    context = ssl.create_default_context(cafile=s['ca'])
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(s['cert'], s['key'])
    context.load_verify_locations(cafile=s['crl'])
    context.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    pe = PEClient(s['url'], context, s['peerSHA256'])
    receiver = None
    try:
        def checkpoint(point):
            if request.get('fault') == point:
                print(json.dumps({'checkpoint': point}), flush=True)
                os.kill(os.getpid(), signal.SIGKILL)
        receiver = DurableReceiver(s['store'], s['manifest'], TelemetryReceiver, pe,
            owner=s['owner'], session='session-1', collector_epoch='epoch-1',
            expected_peer_sha256=s['peerSHA256'], create=request['mode']=='init')
        if request['mode'] == 'init':
            receiver.provision()
            result = receiver.reconcile(checkpoint)
        elif request['mode'] == 'reconcile':
            result = receiver.reconcile(checkpoint)
        elif request['mode'] == 'inspect':
            result = receiver.inspect()
        elif request['mode'] == 'accept':
            if request.get('explicitReconcile') is True:
                receiver.reconcile()
            row = request['message']
            result = receiver.accept(row['topic'], row['payload'], now_ms=int(time.time()*1000),
                retained=request.get('retained', False), checkpoint=checkpoint)
        else:
            raise ValueError('Unknown synthetic worker operation')
        print(json.dumps({'result': result, 'tls': pe.tls}))
        return 0
    except Exception as exc:
        print(json.dumps({'error': type(exc).__name__+': '+str(exc)}))
        return 2
    finally:
        if receiver is not None:
            receiver.close()


if __name__ == '__main__':
    raise SystemExit(main())
