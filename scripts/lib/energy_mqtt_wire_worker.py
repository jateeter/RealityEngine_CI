"""Fixture-only internal-network TLS worker. JSON-line stdin/stdout, never a service."""
import json
import sys
import time
from energy_mqtt_subscription import MQTTSubscriber,MQTTPublisher


def emit(value):print(json.dumps(value,separators=(',',':')),flush=True)
def message():
    line=sys.stdin.buffer.readline(65537)
    if not line:return None
    if len(line)>65536 or not line.endswith(b'\n'):raise ValueError('Bounded complete fixture request required')
    value=json.loads(line)
    if not isinstance(value,dict):raise ValueError('Object fixture request required')
    return value

def run():
    sender=receiver=None;pending=None
    try:
        config=message();sender=MQTTPublisher(config['sender']);receiver=MQTTSubscriber(config['receiver'])
        sender.connect();receiver.connect();emit({'ready':True,'senderTLS':sender.tls,'receiverTLS':receiver.tls})
        while (request:=message()) is not None:
            if request.get('op')=='ack' and pending is not None and request.get('packetId')==pending:
                receiver.acknowledge(pending);pending=None;emit({'acknowledged':True});continue
            if request.get('op')!='exchange' or pending is not None:raise ValueError('One explicitly acknowledged fixture delivery at a time')
            receipt=sender.publish_json(request['topic'],request['payload']);deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                received=receiver.poll()
                if received is not None:break
            else:raise TimeoutError('Fixture MQTT delivery absent')
            topic,payload,retained,pending=received
            emit({'receipt':receipt,'topic':topic,'payload':payload,'retained':retained,'packetId':pending})
    except Exception as exc:
        emit({'error':type(exc).__name__+': '+str(exc)[:200]});return 2
    finally:
        if sender:sender.close()
        if receiver:receiver.close()
    return 0

if __name__=='__main__':raise SystemExit(run())
