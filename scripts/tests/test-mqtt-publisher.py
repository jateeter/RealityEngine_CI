#!/usr/bin/env python3
"""Bounded MQTT5 publication framing and acknowledgement validation."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from energy_mqtt_subscription import MQTTPublisher,packet,text

class Publisher(unittest.TestCase):
    def client(self,reply=(0x40,b'\x00\x01')):
        client=MQTTPublisher({'topics':['exact/topic']});client.sock=Mock();client.next_packet=Mock(return_value=reply);return client
    def test_nonretained_qos1_exact_body_and_packet_id(self):
        client=self.client();result=client.publish_json('exact/topic',{'value':'1.2'})
        client.sock.sendall.assert_called_once_with(packet(0x32,text('exact/topic')+b'\x00\x01\x00{"value":"1.2"}'))
        self.assertEqual(result,{'topic':'exact/topic','packetId':1,'reasonCode':0})
    def test_puback_reason16_not_delivery_claim(self):
        self.assertEqual(self.client((0x40,b'\x00\x01\x10\x00')).publish_json('exact/topic',{})['reasonCode'],16)
    def test_wrong_id_packet_reason_or_properties_closes_without_retry(self):
        for reply in [(0x40,b'\x00\x02'),(0x90,b'\x00\x01'),(0x40,b'\x00\x01\x87\x00'),(0x40,b'\x00\x01\x00\x01\x00')]:
            client=self.client(reply);sock=client.sock
            with self.assertRaises(ValueError):client.publish_json('exact/topic',{})
            self.assertIsNone(client.sock);sock.sendall.assert_called_once()
    def test_wrong_topic_payload_and_wildcards_issue_no_write(self):
        client=self.client()
        for topic,payload in [('other',{}),('exact/topic',[]),('exact/topic',{'x':float('nan')})]:
            with self.assertRaises(ValueError):client.publish_json(topic,payload)
        client.sock.sendall.assert_not_called()
        for topics in [['#'],['same','same'],[],['x\x00y']]:
            with self.assertRaises(ValueError):MQTTPublisher({'topics':topics})
    def test_connect_reuses_same_verified_lane_without_subscribing(self):
        with patch('energy_mqtt_subscription.MQTTSubscriber.connect') as connect:
            MQTTPublisher({'topics':['exact/topic']}).connect();connect.assert_called_once_with(subscribe=False)

if __name__=='__main__':unittest.main()
