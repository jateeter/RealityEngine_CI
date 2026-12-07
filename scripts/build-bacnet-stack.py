#!/usr/bin/env python3
"""CI-owned out-of-tree BACnet/SC build using an explicitly provisioned toolchain."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def build(source,output,prefix,cmake,openssl,resume=False):
    source=Path(source).resolve();output=Path(output).absolute();prefix=Path(prefix).resolve()
    if output.resolve().is_relative_to(source):raise ValueError('Out-of-tree build directory required')
    if output.exists() and (not resume or 'CMAKE_HOME_DIRECTORY:INTERNAL='+str(source) not in (output/'CMakeCache.txt').read_text()):raise ValueError('Explicit resume and matching source cache required')
    text=(prefix/'include/lws_config.h').read_text()
    import re
    if not re.search(r'#define\s+LWS_MAX_SMP\s+32\b',text):raise ValueError('libwebsockets LWS_MAX_SMP=32 required')
    output.mkdir(mode=0o700,exist_ok=resume)
    env={**os.environ,'PATH':str(prefix/'bin')+':'+str(Path(cmake).parent)+':/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin','PKG_CONFIG_PATH':str(prefix/'lib/pkgconfig')}
    command=[str(cmake),'-S',str(source),'-B',str(output),'-DBACDL_BSC=ON','-DBACDL_BIP=OFF','-DBACDL_BIP6=OFF','-DBACDL_MSTP=OFF','-DBAC_ROUTING=OFF','-DCMAKE_BUILD_TYPE=Release','-DCMAKE_C_FLAGS=-DRE_BACNET_SC_TLS13_ONLY=1','-DCMAKE_PREFIX_PATH='+str(prefix),'-DOPENSSL_ROOT_DIR='+str(openssl),'-DOPEN_SSL_DIR='+str(openssl),'-DBACNET_STACK_BUILD_APPS=ON']
    with (output/'build.log').open('a') as log:
        subprocess.run(command,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        subprocess.run([str(cmake),'--build',str(output),'--target','bacbtm','sc-hub','readprop','readpropm','writeprop','-j4'],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    binaries={}
    for name in ['bacbtm','bacschub','bacrp','bacrpm','bacwp']:
        p=output/name
        if not p.is_file():raise ValueError('Expected built executable missing: '+name)
        binaries[name]={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    receipt={'kind':'BACNET_SC_COMPONENT_BUILD_NOT_QUALIFICATION','sourceCommit':subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip(),'buildArguments':command[1:],'binaries':binaries,'lwsMaxSmp':32,'bacnetIPFallback':False,'nativeSourceDeliveryVerified':False,'domainAdmission':False}
    (output/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['source','output','prefix','cmake','openssl']:p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--resume',action='store_true')
    a=p.parse_args();print(json.dumps(build(a.source,a.output,a.prefix,a.cmake,a.openssl,a.resume),indent=2))
