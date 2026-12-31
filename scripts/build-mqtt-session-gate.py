#!/usr/bin/env python3
"""Compile with existing native tools and exact public headers. Never install/pull."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('mosquitto-source','cjson-include','openssl-prefix','output'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args();lock=json.loads((ROOT/'plugins/mqtt-session-gate/build-inputs.json').read_text())
    for name,h in lock['headerSHA256'].items():
        if hashlib.sha256((a.mosquitto_source/'include'/name).read_bytes()).hexdigest()!=h:raise ValueError('Mosquitto header drift')
    if hashlib.sha256((a.cjson_include/'cjson/cJSON.h').read_bytes()).hexdigest()!=lock['cjsonHeaderSHA256']:raise ValueError('cJSON declaration header drift')
    if not a.output.is_absolute() or a.output.exists() or a.output.is_symlink() or any((p/'.git').exists() for p in [a.output,*a.output.parents]):raise ValueError('New output outside source repos required')
    compiler=shutil.which('cc')
    if not compiler:raise ValueError('Existing C compiler required; no installation performed')
    source=ROOT/'plugins/mqtt-session-gate';os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=a.output.parent,prefix='mqtt-plugin-build-') as d:
        built=Path(d)/'plugin';command=[compiler,'-std=c11','-Wall','-Wextra','-Werror','-fPIC','-pthread','-I'+str(a.mosquitto_source/'include'),'-I'+str(a.cjson_include),'-I'+str(a.openssl_prefix/'include'),str(source/'plugin.c'),str(source/'session_gate.c'),'-L'+str(a.openssl_prefix/'lib'),'-lcrypto','-o',str(built)]
        command+=['-dynamiclib','-undefined','dynamic_lookup'] if platform.system()=='Darwin' else ['-shared']
        result=subprocess.run(command,capture_output=True,text=True,timeout=60)
        if result.returncode:raise ValueError(result.stderr)
        raw=built.read_bytes()
        with a.output.open('xb') as f:f.write(raw)
    metadata={'kind':'MQTT_SESSION_GATE_NATIVE_BUILD','system':platform.system(),'machine':platform.machine(),'libc':platform.libc_ver(),'artifactSHA256':hashlib.sha256(raw).hexdigest(),'sourceSHA256':{n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in ('plugin.c','session_gate.c','session_gate.h')},'buildInputsSHA256':hashlib.sha256((source/'build-inputs.json').read_bytes()).hexdigest(),'command':command,'linuxBrokerQualified':False,'scope':'Native API compilation only; runtime platform/loader/broker qualification requires approved live packet'}
    with Path(str(a.output)+'.json').open('x') as f:json.dump(metadata,f,indent=2);f.write('\n')
    print(json.dumps({k:metadata[k] for k in ('system','machine','artifactSHA256','linuxBrokerQualified')}))
if __name__=='__main__':main()
