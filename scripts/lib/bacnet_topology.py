"""Owned native SC lifecycle with canonical PKI, build pins and explicit recovery.

This owns processes and certificates, never field authority or Source allocation.
A changed CRL requires fresh native TLS contexts; it is never treated as live
revocation of already established sockets without an owned topology restart.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import threading
import uuid
from urllib.parse import urlsplit
import re_pki

CI = Path(__file__).resolve().parents[2]
PKI_LOCK = threading.RLock()


def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic(path, data, mode=0o600):
    path=Path(path);temp=path.with_name(path.name+'.next-'+uuid.uuid4().hex)
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())
    os.replace(temp,path)
    parent=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(parent)
    finally:os.close(parent)


def private_json(path):
    path=Path(path);info=path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1
            or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_size>1048576):
        raise ValueError('Private single-link native identity required')
    return json.loads(path.read_text())


@contextmanager
def pki_scope(directory, openssl):
    with PKI_LOCK:
        before={key:os.environ.get(key) for key in ('RE_PKI_DIR','PATH')}
        os.environ['RE_PKI_DIR']=str(directory)
        os.environ['PATH']=str(Path(openssl).parent)+':'+os.environ['PATH']
        try:yield
        finally:
            for key,value in before.items():
                if value is None:os.environ.pop(key,None)
                else:os.environ[key]=value


class NativeTopology:
    def __init__(self, manifest, build, directory, openssl, *, create=False, expected_owner=None):
        from provisioning import validate_manifest,manifest_sha256
        self.manifest=validate_manifest(manifest);self.manifest_sha=manifest_sha256(self.manifest)
        self.build=Path(build).resolve(strict=True);self.root=Path(directory).absolute()
        self.openssl=Path(openssl).resolve(strict=True);self.children=[];self.logs=[]
        self.lock_fd=None;self.url=None;self.crl_sha=None
        if self.root.is_symlink():raise ValueError('Native state cannot be a symlink')
        if create:self.root.mkdir(mode=0o700,parents=False,exist_ok=False)
        self.root=self.root.resolve(strict=True)
        metadata=self.root.stat()
        if (metadata.st_uid!=os.getuid() or metadata.st_mode&0o077
                or not stat.S_ISDIR(metadata.st_mode)
                or any((parent/'.git').exists() for parent in [self.root,*self.root.parents])):
            raise ValueError('Private out-of-repository native state required')
        self.receipt=json.loads((self.build/'build-receipt.json').read_text())
        profile=CI/'config/transport-profile.json'
        if (self.receipt.get('crlRequired') is not True
                or set(self.receipt.get('binaries',{}))!={'bacbtm','bacschub','bacrp','bacrpm','bacwp'}
                or self.receipt.get('transportProfileSHA256')!=digest(profile)
                or any(not (self.build/name).is_file() or digest(self.build/name)!=row['sha256']
                       for name,row in self.receipt['binaries'].items())):
            raise ValueError('Pinned canonical-profile native build required')
        lock_path=self.root/'native-owner.lock'
        self.lock_fd=os.open(lock_path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.identity_path=self.root/'native-identity.json'
            binding={'manifestSHA256':self.manifest_sha,
                     'transportProfileSHA256':digest(profile),
                     'binaries':{name:row['sha256'] for name,row in self.receipt['binaries'].items()}}
            if create:
                if expected_owner is not None:raise ValueError('Creation cannot adopt a supplied owner')
                self.identity={'ownerId':str(uuid.uuid4()),**binding}
                self._issue_material()
                self.identity['caSHA256']=digest(self.root/'pki/ca.pem')
                atomic(self.identity_path,json.dumps(self.identity,sort_keys=True).encode())
            else:
                self.identity=private_json(self.identity_path)
                if (not expected_owner or self.identity.get('ownerId')!=expected_owner
                        or {k:self.identity.get(k) for k in binding}!=binding):
                    raise ValueError('Existing native owner/build/manifest differs; no reseed')
                self._check_material()
            self.pki=self.root/'pki'
        except BaseException:
            self.close();raise

    def _issue_material(self):
        with pki_scope(self.root/'authority',self.openssl):
            re_pki.init()
            peers=[self.manifest['hub']['peerName'],*[d['peerName'] for d in self.manifest['devices']],'source-observer']
            if len(set(peers))!=len(peers):raise ValueError('Observer and device identities overlap')
            for name in peers:re_pki.issue(name,'both',['localhost'],['127.0.0.1'],None)
        self._copy_material()

    def _check_material(self):
        if self.identity.get('caSHA256')!=digest(self.root/'authority/ca/ca.crt'):
            raise ValueError('Native CA identity changed; explicit owner recovery required')
        with pki_scope(self.root/'authority',self.openssl):
            peers=[self.manifest['hub']['peerName'],*[d['peerName'] for d in self.manifest['devices']],'source-observer']
            known={row['name']:row for row in re_pki.status()}
            for name in peers:
                if name not in known or known[name].get('revoked'):
                    raise ValueError('Required native peer absent or revoked; explicit owner rotation required')
                re_pki.verify(name)
        self._copy_material()

    def _copy_material(self):
        target=self.root/'pki';target.mkdir(mode=0o700,exist_ok=True)
        if target.is_symlink() or target.resolve().parent!=self.root:
            raise ValueError('Native peer material cannot escape its owner state')
        with pki_scope(self.root/'authority',self.openssl):
            peers=[self.manifest['hub']['peerName'],*[d['peerName'] for d in self.manifest['devices']],'source-observer']
            for name in peers:
                material=re_pki.paths(name)
                for key,suffix in [('cert','.pem'),('key','.key')]:atomic(target/(name+suffix),Path(material[key]).read_bytes())
            atomic(target/'ca.pem',(self.root/'authority/ca/ca.crt').read_bytes())
            atomic(target/'ca.crl',(self.root/'authority/ca/ca.crl').read_bytes())
        self.crl_sha=digest(target/'ca.crl')

    def environment(self, peer):
        allowed={self.manifest['hub']['peerName'],*[d['peerName'] for d in self.manifest['devices']],'source-observer'}
        if peer not in allowed:raise ValueError('Unprovisioned native peer')
        if not self.url:raise ValueError('Native topology not started')
        env={k:v for k,v in os.environ.items() if not k.startswith(('BACNET_','RE_TLS_','RE_BACNET_'))}
        return {**env,'BACNET_DATALINK':'bsc','BACNET_SC_PRIMARY_HUB_URI':self.url,
                'BACNET_SC_SELFSIGNED_ENABLED':'0','BACNET_SC_ISSUER_1_CERTIFICATE_FILE':'pki/ca.pem',
                'BACNET_SC_OPERATIONAL_CERTIFICATE_FILE':'pki/'+peer+'.pem',
                'BACNET_SC_OPERATIONAL_CERTIFICATE_PRIVATE_KEY_FILE':'pki/'+peer+'.key',
                'RE_BACNET_TLS_CRL':'pki/ca.crl','BACNET_APDU_TIMEOUT':'1000','BACNET_APDU_RETRIES':'1'}

    def start(self, snapshots):
        if self.children:raise ValueError('Owned topology already running')
        if set(snapshots)!={d['id'] for d in self.manifest['devices']}:raise ValueError('Every device requires a bounded snapshot')
        self._check_material()
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        self.url='wss://127.0.0.1:'+str(port)
        def spawn(name,arguments,env):
            log=(self.root/(name+'-'+uuid.uuid4().hex+'.log')).open('w');self.logs.append(log)
            child=subprocess.Popen(arguments,cwd=self.root,env={**env,'RE_BACNET_PARENT_PID':str(os.getpid())},stdout=log,stderr=subprocess.STDOUT)
            self.children.append(child)
        try:
            hub=self.manifest['hub'];env=self.environment(hub['peerName'])
            env['BACNET_SC_HUB_FUNCTION_BINDING']='127.0.0.1:'+str(port)
            spawn('hub',[str(self.build/'bacschub'),str(hub['deviceInstance'])],env)
            for device in self.manifest['devices']:
                snapshot=Path(snapshots[device['id']]).resolve(strict=True)
                if not snapshot.is_relative_to(self.root):raise ValueError('Only owned snapshot files may be served')
                spawn(device['id'],[str(self.build/'bacbtm'),str(device['deviceInstance']),str(snapshot)],self.environment(device['peerName']))
        except BaseException:
            self.stop();raise
        return {'ownerId':self.identity['ownerId'],'hubUrl':self.url,'deviceInstances':[d['deviceInstance'] for d in self.manifest['devices']]}

    def check(self):
        if (not self.children or any(child.poll() is not None for child in self.children)
                or digest(self.root/'authority/ca/ca.crl')!=self.crl_sha):
            raise ValueError('Native topology stopped or CRL changed; invalidate Sources and restart owned contexts')
        return True

    def restart_for_crl(self, snapshots):
        # The caller invalidates its Source fleet before this operation and
        # requires new observations afterward. No actuation is repeated here.
        self.stop();return self.start(snapshots)

    def stop(self):
        errors=[]
        for child in reversed(self.children):
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    try:child.wait(timeout=5)
                    except subprocess.TimeoutExpired:errors.append(child.pid)
        self.children=[]
        for log in self.logs:log.close()
        self.logs=[]
        if errors:raise ValueError('Owned native processes failed to stop')

    def close(self):
        try:self.stop()
        finally:
            if self.lock_fd is not None:
                os.close(self.lock_fd);self.lock_fd=None
