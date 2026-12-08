"""Native SC policy probes; static CRL-context verification is not live reload."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit


def run_probes(*, build, output, environment):
    sys.path.insert(0,str(Path(__file__).resolve().parent/'lib'))
    import re_pki
    openssl='/opt/homebrew/opt/openssl@3.5/bin/openssl'
    base=environment('observer');endpoint=urlsplit(base['BACNET_SC_PRIMARY_HUB_URI'])
    results=[];children=[];logs=[]
    def tls(label, port, cert='observer', options=(), accept=False, markers=()):
        command=[openssl,'s_client','-connect','127.0.0.1:'+str(port),'-tls1_3','-brief','-verify_return_error',
                 '-CAfile',str(output/'pki/ca.pem'),'-cert',str(output/('pki/'+cert+'.pem')),
                 '-key',str(output/('pki/'+cert+'.key')),*options]
        if not accept:command.append('-ign_eof')
        result=subprocess.run(command,input='' if accept else 'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n',text=True,capture_output=True,timeout=8)
        text=result.stdout+result.stderr;(output/(label+'.log')).write_text(text)
        if accept:
            if result.returncode or 'TLSv1.3' not in text or 'Verification: OK' not in text:
                raise ValueError('Positive native TLS probe failed: '+label)
        elif result.returncode==0 or not any(m in text.lower() for m in markers):
            raise ValueError('Specific native TLS rejection not proved: '+label)
        results.append({'case':label,'result':'PASS'})
    saved=os.environ.get('RE_PKI_DIR')
    try:
        tls('SC_CANONICAL_TLS_POSITIVE',endpoint.port,accept=True)
        tls('SC_NON_PROFILE_CIPHER_REFUSED',endpoint.port,options=('-ciphersuites','TLS_AES_128_GCM_SHA256'),markers=('handshake failure',))
        tls('SC_NON_PROFILE_GROUP_REFUSED',endpoint.port,options=('-groups','P-256'),markers=('handshake failure','no suitable key share'))
        missing=subprocess.run([str(build/'bacrp'),'3900002','0','1','85'],cwd=output,
                               env={**base,'RE_BACNET_TLS_CRL':'pki/absent.crl'},capture_output=True,text=True,timeout=8)
        (output/'missing-crl-client.log').write_text(missing.stdout+missing.stderr)
        if missing.returncode!=2 or 'Canonical BACnet TLS profile/CRL failed' not in missing.stderr:
            raise ValueError('Missing CRL did not fail closed')
        results.append({'case':'SC_MISSING_CRL_FAILS_CLOSED','result':'PASS'})
        # Issue and revoke a dedicated probe identity. The normal observer stays
        # valid. Build a new hub context from the updated CRL, not a fake error.
        os.environ['RE_PKI_DIR']=str(output/'sc-authority')
        for name in ('revoked-probe','revocation-hub'):
            re_pki.issue(name,'both',['localhost'],['127.0.0.1'],None)
            material=re_pki.paths(name)
            for source,suffix in [('cert','.pem'),('key','.key')]:
                target=output/('pki/'+name+suffix);target.write_bytes(Path(material[source]).read_bytes());target.chmod(0o600)
        re_pki.revoke('revoked-probe')
        crl=output/'pki/ca.crl';crl.write_bytes((output/'sc-authority/ca/ca.crl').read_bytes())
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        hubenv={**environment('revocation-hub'),'BACNET_SC_HUB_FUNCTION_BINDING':'127.0.0.1:'+str(port),
                'BACNET_SC_PRIMARY_HUB_URI':'wss://127.0.0.1:'+str(port)}
        log=(output/'revocation-hub.log').open('w');logs.append(log)
        child=subprocess.Popen([str(build/'bacschub'),'3900099'],cwd=output,env=hubenv,stdout=log,stderr=subprocess.STDOUT);children.append(child)
        deadline=time.monotonic()+10
        while True:
            try:
                with socket.create_connection(('127.0.0.1',port),timeout=.2):break
            except OSError:
                if child.poll() is not None or time.monotonic()>=deadline:raise ValueError('Revocation probe hub unavailable')
                time.sleep(.05)
        tls('SC_NEW_CRL_CONTEXT_ACCEPTS_VALID_OBSERVER',port,accept=True)
        tls('SC_NEW_CRL_CONTEXT_REFUSES_REVOKED_CLIENT',port,cert='revoked-probe',markers=('certificate revoked',))
    finally:
        if saved is None:os.environ.pop('RE_PKI_DIR',None)
        else:os.environ['RE_PKI_DIR']=saved
        for child in children:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        for log in logs:log.close()
        report={'kind':'ACTUAL_NATIVE_SC_CANONICAL_PROFILE_PROBES','results':results,'passed':len(results)==6,
                'liveCRLReloadVerified':False,'domainAdmission':False}
        (output/'sc-profile-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('SC policy probe cases incomplete')
    return report
