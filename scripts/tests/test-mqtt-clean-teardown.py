#!/usr/bin/env python3
import sys
from pathlib import Path
from unittest.mock import Mock,patch
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from energy_mqtt_subscription import MQTTSubscriber,MQTTPublisher,MQTTPublicationDenied,MQTTConnectDenied,packet
class Teardown(unittest.TestCase):
    def test_disconnect_precedes_tls_notify_and_is_idempotent(self):
        c=MQTTSubscriber({});sock=Mock();raw=Mock();sock.unwrap.return_value=raw;c.sock=sock;c.mqtt_connected=True
        result=c.close();self.assertEqual(sock.method_calls[:3],[('settimeout',(2,),{}),('sendall',(packet(0xe0,b'\x00\x00'),),{}),('unwrap',(),{})])
        self.assertTrue(result['mqttDisconnectSent']);self.assertTrue(result['tlsCloseNotifyComplete']);self.assertEqual(result['errors'],[]);raw.close.assert_called_once();sock.shutdown.assert_not_called()
        self.assertIs(c.close(),result)
    def test_connect_denial_is_tls_only_close_with_exact_receipt(self):
        import hashlib
        c=MQTTSubscriber({'url':'mqtts://localhost:38883','ca':'ca','crl':'crl','cert':'cert','key':'key','peerSHA256':hashlib.sha256(b'peer').hexdigest(),'clientId':'foreign.primary','username':'producer','keepAlive':60})
        sock=Mock();sock.getpeercert.return_value=b'peer';sock.version.return_value='TLSv1.3';sock.cipher.return_value=('TLS_AES_256_GCM_SHA384','TLSv1.3',256);ctx=Mock();ctx.verify_flags=0;ctx.wrap_socket.return_value=sock;c.next_packet=Mock(return_value=(0x20,b'\x00\x87\x00'))
        with patch('energy_mqtt_subscription.ssl.create_default_context',return_value=ctx),patch('energy_mqtt_subscription.socket.create_connection'):
            with self.assertRaises(MQTTConnectDenied) as e:c.connect()
        self.assertEqual(e.exception.receipt['rawCONNACKBodyHex'],'008700');self.assertEqual(e.exception.receipt['reasonCode'],135)
        self.assertEqual(c.close_report['mode'],'tls_only');self.assertFalse(c.close_report['mqttDisconnectSent']);self.assertTrue(c.close_report['tlsCloseNotifyComplete']);self.assertEqual(sock.sendall.call_count,1)
    def test_error_before_connection_uses_abort_without_mqtt_frame(self):
        c=MQTTSubscriber({});sock=Mock();c.sock=sock;c.tls_established=True;c.close(graceful=False)
        sock.sendall.assert_not_called();sock.unwrap.assert_not_called()
    def test_abort_never_sends_mqtt_disconnect_or_unwrap(self):
        c=MQTTSubscriber({});sock=Mock();c.sock=sock;c.mqtt_connected=True;result=c.close(graceful=False)
        sock.sendall.assert_not_called();sock.unwrap.assert_not_called();sock.shutdown.assert_called_once();self.assertEqual(result['mode'],'abort')
    def test_valid_denial_keeps_raw_receipt_and_closes_cleanly(self):
        c=MQTTPublisher({'topics':['exact/topic'],'clientId':'collector-negative'});sock=Mock();c.sock=sock;c.mqtt_connected=True;c.next_packet=Mock(return_value=(0x40,b'\x00\x01\x87\x00'))
        with self.assertRaises(MQTTPublicationDenied) as e:c.publish_json('exact/topic',{})
        self.assertEqual(e.exception.receipt,{'topic':'exact/topic','packetId':1,'reasonCode':135,'clientId':'collector-negative','rawPUBACKBodyHex':'00018700'})
        self.assertTrue(c.close_report['tlsCloseNotifyComplete']);self.assertIsNone(c.sock)
    def test_teardown_failure_does_not_mask_denial(self):
        c=MQTTPublisher({'topics':['exact/topic']});sock=Mock();sock.unwrap.side_effect=TimeoutError('test TLS close timeout');c.sock=sock;c.mqtt_connected=True;c.next_packet=Mock(return_value=(0x40,b'\x00\x01\x87\x00'))
        with self.assertRaises(MQTTPublicationDenied):c.publish_json('exact/topic',{})
        self.assertFalse(c.close_report['tlsCloseNotifyComplete']);self.assertIn('TimeoutError',c.close_report['errors'][0]);sock.close.assert_called_once()
    def test_malformed_denial_properties_abort_not_clean_success(self):
        c=MQTTPublisher({'topics':['exact/topic']});sock=Mock();c.sock=sock;c.mqtt_connected=True;c.next_packet=Mock(return_value=(0x40,b'\x00\x01\x87\x01\x00'))
        with self.assertRaisesRegex(ValueError,'properties'):c.publish_json('exact/topic',{})
        self.assertEqual(c.close_report['mode'],'abort');sock.unwrap.assert_not_called()
if __name__=='__main__':unittest.main()
