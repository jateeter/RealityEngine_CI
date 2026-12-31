#!/usr/bin/env python3
"""Compile exact public Mosquitto API adapter with mock callbacks, no broker."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[2]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('mosquitto-source','cjson-include','openssl-prefix'):p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--sanitize',action='store_true');a=p.parse_args();openssl=str(a.openssl_prefix/'bin/openssl');source=ROOT/'plugins/mqtt-session-gate'
    with tempfile.TemporaryDirectory(prefix='mqtt-adapter-unit-') as d:
        root=Path(d);root.chmod(0o700)
        subprocess.run([openssl,'req','-new','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:secp384r1','-nodes','-keyout',str(root/'fixture-key'),'-out',str(root/'fixture-cert'),'-subj','/CN=fixture-producer','-days','1'],capture_output=True,check=True)
        der=subprocess.check_output([openssl,'x509','-in',str(root/'fixture-cert'),'-outform','DER']);pin=hashlib.sha256(der).hexdigest()
        policy=root/'policy';policy.write_text(f'EI_MQTT_SESSION_POLICY_V1\tfixture\t1700000600\nfixture-producer\tfixture.primary\t{pin}\t1\t0\tapproval1\tprimary\n');policy.chmod(0o600)
        command=['cc','-std=c11','-Wall','-Wextra','-Werror','-pthread','-DSG_TEST_CLOCK','-I'+str(a.mosquitto_source/'include'),'-I'+str(a.cjson_include),'-I'+str(a.openssl_prefix/'include'),str(source/'plugin.c'),str(source/'session_gate.c'),str(source/'test_adapter.c'),'-L'+str(a.openssl_prefix/'lib'),'-lcrypto','-o',str(root/'adapter')]
        if a.sanitize:command+=['-fsanitize=address,undefined','-fno-omit-frame-pointer']
        subprocess.run(command,check=True);subprocess.run([str(root/'adapter'),str(policy),str(root/'journal'),str(root/'fixture-cert')],check=True)
if __name__=='__main__':main()
