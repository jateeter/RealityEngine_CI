#!/usr/bin/env python3
"""Actual isolated BACnet/SC component loop; no domain admission or native PE claim."""
import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time


def run(repo,build,output,flow=None):
    repo=Path(repo).resolve();build=Path(build).resolve();output=Path(output).absolute()
    if output.exists() or output.resolve().is_relative_to(repo):raise ValueError('New private run directory required')
    output.mkdir(mode=0o700);pki=output/'pki';pki.mkdir(mode=0o700)
    sys.path.insert(0,str(repo/'integration/realityengine'))
    from btm_simulator import Plant,signature
    openssl='/opt/homebrew/opt/openssl@3.5/bin/openssl';logs=[];children=[];stop=threading.Event();lock=threading.Lock()
    def issue(name):
        subprocess.run([openssl,'req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes','-keyout',str(pki/(name+'.key')),'-out',str(pki/(name+'.csr')),'-subj','/CN='+name],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        ext=pki/(name+'.ext');ext.write_text('basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyAgreement\nextendedKeyUsage=serverAuth,clientAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n')
        subprocess.run([openssl,'x509','-req','-in',str(pki/(name+'.csr')),'-CA',str(pki/'ca.pem'),'-CAkey',str(pki/'ca.key'),'-CAcreateserial','-out',str(pki/(name+'.pem')),'-days','2','-extfile',str(ext)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        (pki/(name+'.key')).chmod(0o600)
    subprocess.run([openssl,'req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes','-keyout',str(pki/'ca.key'),'-out',str(pki/'ca.pem'),'-days','2','-subj','/CN=Task-owned BACnet SC CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    (pki/'ca.key').chmod(0o600)
    for name in ['hub','plant','observer']:issue(name)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    url='wss://127.0.0.1:'+str(port)
    base={**os.environ,'BACNET_DATALINK':'bsc','BACNET_SC_PRIMARY_HUB_URI':url,'BACNET_SC_SELFSIGNED_ENABLED':'0','BACNET_SC_ISSUER_1_CERTIFICATE_FILE':'pki/ca.pem','BACNET_APDU_TIMEOUT':'1000','BACNET_APDU_RETRIES':'1'}
    for key in ['BACNET_SC_FAILOVER_HUB_URI','BACNET_SC_DIRECT_CONNECT_BINDING','BACNET_SC_DIRECT_CONNECT_ACCEPT_URLS','BACNET_SC_HUB_FUNCTION_BINDING']:base.pop(key,None)
    def environment(name):return {**base,'BACNET_SC_OPERATIONAL_CERTIFICATE_FILE':'pki/'+name+'.pem','BACNET_SC_OPERATIONAL_CERTIFICATE_PRIVATE_KEY_FILE':'pki/'+name+'.key'}
    profile={'runId':'synthetic.bacnet.sc.btm','syntheticOnly':True,'assets':[{'id':'pcc','kind':'pcc'},{'id':'load','kind':'critical_load','parameters':{'rated_kw':'5'}},{'id':'pv','kind':'pv','parameters':{'rated_kw':'2'}},{'id':'battery','kind':'storage','parameters':{'rated_kw':'4','capacity_kwh':'10','stored_kwh':'5'}},{'id':'breaker','kind':'breaker'},{'id':'protection','kind':'protection'}]}
    plant=Plant(profile);snapshot=output/'points.csv';authority=os.urandom(32);results=[]
    def publish():
        with lock:
            plant.step(100)
            rows=[(1,plant.grid_kw,'pcc.net_import_kw'),(2,Decimal(plant.assets['pv']['state']['active_power_kw']),'pv.active_power_kw'),(3,Decimal(plant.assets['battery']['state']['active_power_kw']),'storage.active_power_kw')]
            temp=output/'points.next';temp.write_text(''.join(f'{i},48,{v},0,synthetic.{name}\n' for i,v,name in rows));temp.chmod(0o600);temp.replace(snapshot)
    def ticker():
        while not stop.is_set():publish();stop.wait(.1)
    publish();thread=threading.Thread(target=ticker,daemon=True);thread.start()
    def spawn(name,args,env):
        work=output/name;work.mkdir();log=(work/'process.log').open('w');logs.append(log)
        child=subprocess.Popen([str(build/args[0]),*args[1:]],env=env,cwd=output,stdout=log,stderr=subprocess.STDOUT);children.append(child);return child
    def read(label,property_id='85'):
        result=subprocess.run([str(build/'bacrp'),'3900002','0','1',property_id],env=environment('observer'),cwd=output,text=True,capture_output=True,timeout=25)
        (output/(label+'.stdout')).write_text(result.stdout);(output/(label+'.stderr')).write_text(result.stderr)
        if result.returncode!=0:raise ValueError('BACnet ReadProperty failed: '+label+'; '+result.stderr[-250:])
        return result.stdout.strip()
    try:
        hubenv=environment('hub');hubenv['BACNET_SC_HUB_FUNCTION_BINDING']='127.0.0.1:'+str(port)
        spawn('hub',['bacschub','3900001'],hubenv);spawn('plant',['bacbtm','3900002',str(snapshot)],environment('plant'))
        # Allow native SC connect/discovery, bounded by actual read timeouts.
        deadline=time.monotonic()+35
        while True:
            try:before=read('before');break
            except (ValueError,subprocess.TimeoutExpired):
                if time.monotonic()>=deadline:raise
                time.sleep(.25)
        if abs(Decimal(before)-Decimal('3'))>Decimal('.001'):raise ValueError('Independent import oracle mismatch: '+before)
        for version,accept in [('tls1_3',True),('tls1_2',False)]:
            cmd=[openssl,'s_client','-connect','127.0.0.1:'+str(port),'-'+version,'-brief','-verify_return_error','-CAfile',str(pki/'ca.pem'),'-cert',str(pki/'observer.pem'),'-key',str(pki/'observer.key')]
            tls=subprocess.run(cmd,input='',text=True,capture_output=True,timeout=8)
            text=tls.stdout+tls.stderr;(output/(version+'.log')).write_text(text)
            if accept and (tls.returncode!=0 or 'TLSv1.3' not in text or 'Verification: OK' not in text):raise ValueError('TLS1.3 bilateral certificate probe failed')
            if not accept and (tls.returncode==0 or 'protocol version' not in text.lower()):raise ValueError('TLS1.2 protocol rejection not established')
            results.append({'case':version.upper()+'_ACCEPTED' if accept else 'TLS12_REFUSED','result':'PASS'})
        missing_cert=subprocess.run([openssl,'s_client','-connect','127.0.0.1:'+str(port),'-tls1_3','-brief','-verify_return_error','-CAfile',str(pki/'ca.pem'),'-ign_eof'],input='GET / HTTP/1.1\r\nHost: localhost\r\n\r\n',text=True,capture_output=True,timeout=8)
        text=missing_cert.stdout+missing_cert.stderr;(output/'missing-client-cert.log').write_text(text)
        if missing_cert.returncode==0 or 'certificate required' not in text.lower():raise ValueError('Client-certificate requirement not established')
        results.append({'case':'MISSING_CLIENT_CERTIFICATE_REFUSED','result':'PASS'})
        results.append({'case':'BACNET_SC_READ_BEFORE_DISPATCH','result':'PASS','expectedKw':'3','actual':before})
        if flow is not None:
            flow(repo=repo,build=build,output=output,environment=environment,
                 plant=plant,lock=lock,publish=publish,stop=stop)
        with lock:
            command={'intentId':'signed-dispatch-one','runId':profile['runId'],'assetId':'battery','operation':'dispatch_kw','value':'3','issuedAtMs':0,'expiresAtMs':1000}
            receipt=plant.dispatch(command,signature(command,authority),authority,0)
        publish();after=read('after')
        if abs(Decimal(after))>Decimal('.001'):raise ValueError('Actuation/readback oracle mismatch: '+after)
        results.append({'case':'SIGNED_HARNESS_DISPATCH_THEN_NATIVE_BACNET_READBACK','result':'PASS','expectedKw':'0','actual':after})
        (output/'dispatch-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
        denied=subprocess.run([str(build/'bacwp'),'3900002','0','1','85','16','-1','4','99'],env=environment('observer'),cwd=output,text=True,capture_output=True,timeout=25)
        (output/'write-denial.log').write_text(denied.stdout+'\n'+denied.stderr)
        if denied.returncode==0:raise ValueError('Remote BACnet write unexpectedly accepted')
        unchanged=read('after-denied-write')
        if abs(Decimal(unchanged))>Decimal('.001'):raise ValueError('Denied write changed observation')
        results.append({'case':'REMOTE_BACNET_WRITE_REJECTED_UNCHANGED_READBACK','result':'PASS'})
        stop.set();thread.join(timeout=2);time.sleep(3)
        quality=read('stale-reliability','103')
        if 'communication' not in quality.lower() and quality!='12':raise ValueError('Stale snapshot not marked unreliable: '+quality)
        results.append({'case':'STALE_PUBLISHER_READBACK_UNRELIABLE','result':'PASS','actual':quality})
        unsafe=subprocess.run([str(build/'bacbtm'),'3900003',str(snapshot)],env={**environment('plant'),'BACNET_SC_SELFSIGNED_ENABLED':'1'},cwd=output,text=True,capture_output=True,timeout=3)
        if unsafe.returncode!=2:raise ValueError('Certificate bypass not refused')
        results.append({'case':'CERTIFICATE_BYPASS_CONFIGURATION_REFUSED','result':'PASS'})
    finally:
        stop.set();thread.join(timeout=2)
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        for log in logs:log.close()
        report={'kind':'ACTUAL_ISOLATED_BACNET_SC_COMPONENT_NOT_DOMAIN_ACCEPTANCE','results':results,'passed':len(results)==8,'synthetic':True,'hubUrl':url,'fixtureProfile':profile,'sourceScope':'THREE_NATIVE_ANALOG_INPUT_POINTS','nativePEIngressVerified':False,'agenticDispatchTransportVerified':False,'actuationAuthority':'TASK_OWNED_SIGNED_HARNESS_NOT_LIVE_AGENT','fullBehindMeterSimulationVerified':False,'fsgimCoverageVerified':False,'domainAdmission':False}
        (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['repo','build','output']:p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();print(json.dumps(run(a.repo,a.build,a.output),indent=2))
