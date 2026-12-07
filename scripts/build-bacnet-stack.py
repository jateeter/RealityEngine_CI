#!/usr/bin/env python3
"""CI-owned out-of-tree BACnet/SC build using an explicitly provisioned toolchain."""
import argparse
import hashlib
import json
import os
import re
import shlex
from pathlib import Path
import subprocess


def build(source,output,prefix,cmake,openssl,resume=False):
    source=Path(source).resolve();output=Path(output).absolute();prefix=Path(prefix).resolve()
    if output.resolve().is_relative_to(source):raise ValueError('Out-of-tree build directory required')
    if output.exists() and (not resume or 'CMAKE_HOME_DIRECTORY:INTERNAL='+str(source) not in (output/'CMakeCache.txt').read_text()):raise ValueError('Explicit resume and matching source cache required')
    text=(prefix/'include/lws_config.h').read_text()
    if not re.search(r'#define\s+LWS_MAX_SMP\s+32\b',text):raise ValueError('libwebsockets LWS_MAX_SMP=32 required')
    profile_path=Path(__file__).resolve().parents[1]/'config/transport-profile.json'
    profile=json.loads(profile_path.read_text())
    suites=profile['tls']['cipherSuites']
    groups=profile['tls']['keyExchangeGroups']['preferred']+profile['tls']['keyExchangeGroups']['fallback']
    if (profile['tls']['versions']!=['TLSv1.3'] or not suites or not groups
            or any(not re.fullmatch(r'TLS_[A-Z0-9_]+',v) for v in suites)
            or any(not re.fullmatch(r'[A-Za-z0-9]+',v) for v in groups)):
        raise ValueError('Unsupported canonical TLS profile')
    output.mkdir(mode=0o700,exist_ok=resume)
    header=output/'re-bacnet-transport-profile.h'
    header.write_text('#define RE_BACNET_PROFILE_CIPHERS '+json.dumps(':'.join(suites))+'\n'
                      +'#define RE_BACNET_PROFILE_GROUPS '+json.dumps(':'.join(groups))+'\n')
    env={**os.environ,'PATH':str(prefix/'bin')+':'+str(Path(cmake).parent)+':/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin','PKG_CONFIG_PATH':str(prefix/'lib/pkgconfig')}
    command=[str(cmake),'-S',str(source),'-B',str(output),'-DBACDL_BSC=ON','-DBACDL_BIP=OFF','-DBACDL_BIP6=OFF','-DBACDL_MSTP=OFF','-DBAC_ROUTING=OFF','-DCMAKE_BUILD_TYPE=Release','-DCMAKE_C_FLAGS=-DRE_BACNET_SC_TLS13_ONLY=1 -include '+shlex.quote(str(header)),'-DCMAKE_PREFIX_PATH='+str(prefix),'-DOPENSSL_ROOT_DIR='+str(openssl),'-DOPEN_SSL_DIR='+str(openssl),'-DBACNET_STACK_BUILD_APPS=ON']
    with (output/'build.log').open('a') as log:
        subprocess.run(command,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        subprocess.run([str(cmake),'--build',str(output),'--target','bacbtm','sc-hub','readprop','readpropm','writeprop','-j4'],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    binaries={}
    for name in ['bacbtm','bacschub','bacrp','bacrpm','bacwp']:
        p=output/name
        if not p.is_file():raise ValueError('Expected built executable missing: '+name)
        binaries[name]={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    receipt={'kind':'BACNET_SC_COMPONENT_BUILD_NOT_QUALIFICATION','sourceCommit':subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip(),'buildArguments':command[1:],'binaries':binaries,'sourceInputs':{str(p.relative_to(source)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source/'CMakeLists.txt',source/'apps/realityengine-btm/main.c',source/'ports/bsd/websocket-cli.c',source/'ports/bsd/websocket-srv.c',source/'ports/posix/realityengine-tls.h',source/'ports/linux/websocket-cli.c',source/'ports/linux/websocket-srv.c',source/'apps/sc-hub/main.c',source/'ports/posix/realityengine-parent.h'] if p.is_file()},'lwsMaxSmp':32,'transportProfileSHA256':hashlib.sha256(profile_path.read_bytes()).hexdigest(),'cipherSuites':suites,'groups':groups,'crlRequired':True,'bacnetIPFallback':False,'nativeSourceDeliveryVerified':False,'domainAdmission':False}
    (output/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['source','output','prefix','cmake','openssl']:p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--resume',action='store_true')
    a=p.parse_args();print(json.dumps(build(a.source,a.output,a.prefix,a.cmake,a.openssl,a.resume),indent=2))
