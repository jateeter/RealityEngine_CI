#!/usr/bin/env python3
"""Verify portable MQTT component claims, not runtime reexecution or acceptance."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'lib'))
from energy_evidence_provenance import verify_packet_sources

ROOT=Path(__file__).resolve().parents[1]
packet=ROOT/'docs/handoffs/energy-infrastructure/mqtt-v004-component-evidence.json'
v=json.loads(packet.read_text())
assert v['kind']=='OWNED_SYNTHETIC_MQTT_TLS_COMPONENT_EVIDENCE_NOT_DOMAIN_ACCEPTANCE'
assert v['result']=='PASS_COMPONENT_SCOPE_ONLY'
source_provenance=verify_packet_sources(ROOT,'docs/handoffs/energy-infrastructure/mqtt-v004-component-evidence.json')
assert len(v['results'])==27 and all(r['result']=='PASS' for r in v['results'])
required={'TLS13_TRUSTED_MUTUAL_HANDSHAKE','AUTHORIZED_QOS1_TELEMETRY','EXACT_PAYLOAD_READBACK',
          'consumer-cannot-publish','intruder-denied','foreign-session-denied','commands-denied',
          'wrong-ca-refused','revoked-cert-refused','REVOKED_IDENTITY_CONFIRMED_BY_CRL','PLAINTEXT_REFUSED','TLS12_REFUSED',
          'ACTUAL_WIRE_DUPLICATE_REFUSED','ACTUAL_RETAINED_REFUSED','OWNED_RETAINED_ABSENCE_READBACK',
          'ACTUAL_WIRE_EXPIRED_REFUSED','ACTUAL_WIRE_BAD-QUALITY_REFUSED','ACTUAL_WIRE_UNIT-DRIFT_REFUSED',
          'ACTUAL_WIRE_WRONG-OWNER_REFUSED','ACTUAL_WIRE_WRONG-EPOCH_REFUSED','REJECTIONS_DO_NOT_ADVANCE_RECEIVER',
          'BROKER_RESTART_DOES_NOT_REGRANT_OBSERVATION','FRESH_NEW_OBSERVATION_ACCEPTED',
          'SYNTHETIC_SOURCE_LABEL_PRESERVED','NO_COMMAND_OR_SOURCE_AUTHORITY','OWNED_CONTAINERS_ABSENT','OWNED_NETWORK_ABSENT'}
assert {r['name'] for r in v['results']}==required
for r in v['results']:
    if r['name'] in {'consumer-cannot-publish','intruder-denied','foreign-session-denied','commands-denied'}:
        assert r['details']['mqttReason']==135
for flag in ['physicalRadioQualified','sourceIngressQualified','independentBacnetReadbackQualified','domainAdmission','productionSecurityQualified']:
    assert v[flag] is False
assert len(v['failedAttempts'])==5 and all(r['failuresRetained'] and r['error'] for r in v['failedAttempts'])
assert v['scanFinding']['result']=='BLOCKED_DOCKER_SCOUT_LOGIN_REQUIRED'
assert v['scanFinding']['exitCode']!=0
assert v['authorizationClass']=='DIRECT_CHAT_OWNER_AUTHORIZATION_NOT_SIGNED_CERTIFICATE'
assert len(v['boundaries'])>=5
print('PASS: 27 retained MQTT component results; five failed attempts and scan/qualification limits preserved; not runtime reexecution')
