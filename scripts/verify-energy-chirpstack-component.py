#!/usr/bin/env python3
"""Check retained selected-profile results, not radio/server/domain qualification."""
import hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'lib'))
from energy_evidence_provenance import verify_packet_sources
root=Path(__file__).resolve().parents[1]
v=json.loads((root/'docs/handoffs/energy-infrastructure/mqtt-v004-chirpstack-evidence.json').read_text())
assert v['kind']=='SYNTHETIC_CHIRPSTACK_APPLICATION_EVENTS_OVER_MQTT_TLS_NOT_RADIO_QUALIFICATION'
source_provenance=verify_packet_sources(root,'docs/handoffs/energy-infrastructure/mqtt-v004-chirpstack-evidence.json')
assert len(v['results'])==16 and all(r['result']=='PASS' for r in v['results'])
assert {r['name'] for r in v['results']}=={
 'EXACT_CHIRPSTACK_ENVELOPE_DELIVERED','INDEPENDENT_ENERGY_DECODE','DEVICE_GATEWAY_CLOCK_PROVENANCE_PRESERVED',
 'ACTUAL_CHIRPSTACK_DUPLICATE_REFUSED','CHIRPSTACK_COUNTER-RESET_REFUSED','CHIRPSTACK_WRONG-DEVICE_REFUSED',
 'CHIRPSTACK_WRONG-GATEWAY_REFUSED','CHIRPSTACK_ENCRYPTED-CONTEXT_REFUSED','CHIRPSTACK_EXPIRED_REFUSED',
 'RETAINED_UPLINK_REFUSED','OWNED_UPLINK_RETAINED_ABSENCE','DOWNLINK_BROKER_AUTHORITY_REFUSED',
 'REFUSALS_KEEP_SESSION_COUNTER','FRESH_UPLINK_AFTER_REFUSALS','OWNED_CONTAINERS_ABSENT','OWNED_NETWORK_ABSENT'}
for flag in ['liveChirpStackServerQualified','lorawanJoinOrMicQualified','physicalRadioQualified','sourceIngressQualified','domainAdmission','productionSecurityQualified']:
 assert v[flag] is False
assert v['domainAcceptanceCasesRun']==0
assert v['ownerProfileChoice']=='LoRaWAN through a ChirpStack MQTT integration'
print('PASS: 16 selected-profile synthetic event results retained; no radio/server/Source/admission promotion')
