#!/usr/bin/env python3
"""Check exact current broker scan, inventories and actual live component results."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

p = argparse.ArgumentParser()
p.add_argument('--out', required=True, type=Path)
p.add_argument('--machines', required=True, type=Path)
a = p.parse_args()
image = os.environ['ENERGY_MQTT_IMAGE']
a.out.mkdir(parents=True, exist_ok=False)
root = Path(__file__).resolve().parents[1]
def run(*args):
    subprocess.run(list(args), check=True, cwd=root)
info = json.loads(subprocess.check_output(['docker', 'image', 'inspect', image], text=True))[0]
if info['Config']['User'] != 'mosquitto:mosquitto' or info['Architecture'] != 'arm64':
    raise ValueError('Qualified ARM64/non-root broker required')
identity = subprocess.check_output(['docker','run','--rm','--pull=never','--network','none','--read-only',
    '--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','/bin/sh',image,'-c','id -u; id -g'],text=True).splitlines()
if identity != ['1883', '1883']:
    raise ValueError('Actual default broker UID/GID differs')
default = subprocess.run(['docker','run','--rm','--pull=never','--network','none','--read-only',
    '--cap-drop','ALL','--security-opt','no-new-privileges',image],capture_output=True,text=True,timeout=15)
if default.returncode == 0 or 'Unable to open config file' not in default.stderr:
    raise ValueError('Default startup must refuse missing explicit configuration')
inventory = subprocess.check_output(['docker','run','--rm','--pull=never','--network','none','--read-only',
    '--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','/bin/sh',image,'-c','apk info -v | sort'],text=True)
(a.out/'apk-inventory.txt').write_text(inventory)
run('python3','scripts/test-energy-image-scan.py','--run-dir',str(a.out/'scan'),'--ram-db-cache','--image',image)
scan = json.loads((a.out/'scan/summary.json').read_text())
raw = json.loads((a.out/'scan/output/scan.json').read_text())
if scan['result'] != 'COMPLETE' or scan['findings'] or scan['target'] != image or raw['Metadata']['ImageID'] != info['Id']:
    raise ValueError('Exact complete clean candidate package scan required')
counts = {}
for script, name, expected in [('test-energy-mqtt-tls.py','mqtt',30),('test-energy-chirpstack-mqtt.py','chirpstack',19)]:
    run('python3','scripts/'+script,'--run-dir',str(a.out/name),'--machines',str(a.machines.resolve()))
    result = json.loads((a.out/name/'summary.json').read_text())
    if result['image'] != image or len(result['results']) != expected or any(x['result'] != 'PASS' for x in result['results']):
        raise ValueError('Complete exact-image live qualification required')
    counts[name] = expected
result = {'kind':'V004_MOSQUITTO_REGISTRY_QUALIFICATION','image':image,'imageID':info['Id'],
    'defaultWithoutConfig':'REFUSED',
    'defaultUID':1883,'defaultGID':1883,'sourceRevision':info['Config']['Labels'].get('org.opencontainers.image.revision'),
    'scanReportSHA256':scan['reportSHA256'],'packageFindings':0,
    'apkInventorySHA256':hashlib.sha256(inventory.encode()).hexdigest(), 'runtimeChecks':counts,
    'remainingMosquittoWork':'OPEN','v003':'CLOSED_UNCHANGED','productionDeploymentChanged':False}
(a.out/'qualification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
