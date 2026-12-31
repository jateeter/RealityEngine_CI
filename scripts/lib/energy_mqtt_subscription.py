"""Private cooperating-collector subscription reservations and MQTT5/mTLS reader.

No distributed broker fencing or production role certification is implied.
"""
import fcntl
from contextlib import closing
import hashlib
import json
import os
import re
from pathlib import Path
import socket
import sqlite3
import ssl
import stat
import secrets
import struct
import time
from urllib.parse import urlsplit
from energy_mqtt_receiver import canonical, digest

MAX_PACKET=65536


def private_directory(path, create=False):
    path=Path(path)
    if not path.is_absolute() or path.is_symlink():raise ValueError('Absolute private directory required')
    if create:path.mkdir(mode=0o700,parents=False)
    info=path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError('Private owned directory required')
    if any((p/'.git').exists() for p in [path,*path.parents]):raise ValueError('State must remain outside source repositories')
    return path


class SubscriptionLease:
    """OS locks fence live peers; durable reservations survive crashes.

    A different registry, alias broker ID or malicious unmanaged MQTT client is
    outside this cooperative ownership boundary. Broker ACLs remain required.
    """
    def __init__(self, directory, binding, *, existing_only=False):
        self.root=private_directory(directory);self.binding=binding;self.ident=digest(binding);self.files=[]
        resources=[('broker:'+binding['brokerId'],'client:'+binding['clientId']),
                   *[('broker:'+binding['brokerId'],'topic:'+t) for t in binding['topics']]]
        native='native:'+digest([binding['nativeUrl'],binding['nativePeerSHA256']])
        resources += [(native,'source:'+p['sourceId']) for p in binding['nativeSources']]
        resources += [(native,'cell:'+str(p['offset'])) for p in binding['nativeSources']]
        resources=sorted(set(resources))
        try:
            for authority,resource in resources:
                name=digest([authority,resource])+'.lock'
                fd=os.open(self.root/name,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
                f=os.fdopen(fd,'a+');self.files.append(f);info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:
                    raise ValueError('Private single-link ownership lock required')
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            path=self.root/'subscriptions.sqlite'
            if path.is_symlink():raise ValueError('Registry cannot be a symlink')
            if not path.exists():
                fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
            info=path.stat()
            if info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:raise ValueError('Private registry required')
            with closing(sqlite3.connect(path,timeout=5)) as db, db:
                db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='retirement_receipts'").fetchone():
                    if db.execute('SELECT 1 FROM retirement_receipts WHERE binding=?',(self.ident,)).fetchone():
                        raise ValueError('Retired subscription binding cannot be reactivated')
                db.execute('CREATE TABLE IF NOT EXISTS brokers(id TEXT PRIMARY KEY, binding TEXT NOT NULL)')
                db.execute('CREATE TABLE IF NOT EXISTS reservations(broker TEXT, resource TEXT, owner TEXT, binding TEXT, PRIMARY KEY(broker,resource))')
                broker=canonical(binding['broker'])
                old=db.execute('SELECT binding FROM brokers WHERE id=?',(binding['brokerId'],)).fetchone()
                if existing_only and old is None:raise ValueError('Existing broker reservation required')
                if old is not None and old[0]!=broker:raise ValueError('Broker identity drift; no implicit rebind')
                db.execute('INSERT OR IGNORE INTO brokers VALUES(?,?)',(binding['brokerId'],broker))
                for authority,resource in resources:
                    old=db.execute('SELECT owner,binding FROM reservations WHERE broker=? AND resource=?',(authority,resource)).fetchone()
                    if existing_only and old is None:raise ValueError('Complete existing reservation required')
                    if old is not None and old!=(self.ident,canonical(binding)):
                        raise ValueError('Subscription remains reserved to another binding')
                for authority,resource in resources:
                    db.execute('INSERT OR IGNORE INTO reservations VALUES(?,?,?,?)',(authority,resource,self.ident,canonical(binding)))
        except BaseException:
            self.close();raise

    def close(self):
        for f in reversed(self.files):f.close()
        self.files=[]


def retire_subscription(directory, binding_sha, owner, policy_path):
    """Release only cooperative reservations; source retirement is an owner attestation.

    The protected retirement policy explicitly authorizes this binding and operation.
    Receipt and deletion commit in one FULL-synchronous transaction, with every
    resource lock held. Broker identity tombstones remain to prevent silent rebind.
    """
    from bacnet_topology import private_json
    root=private_directory(directory)
    policy=private_json(policy_path)
    required={'kind','owner','bindingSHA256','authorizedBy','expiresAtMs','producerQuiesced','sourcesRetired'}
    def authorize():
        if (set(policy)!=required or policy['kind']!='MQTT_SUBSCRIPTION_RETIREMENT_V1'
            or private_json(policy_path)!=policy or policy['owner']!=owner or policy['bindingSHA256']!=binding_sha
            or not isinstance(policy['authorizedBy'],str) or not policy['authorizedBy'].strip()
            or type(policy['expiresAtMs']) is not int or time.time_ns()//1000000>=policy['expiresAtMs']
            or policy['producerQuiesced'] is not True or policy['sourcesRetired'] is not True):
            raise ValueError('Explicit unexpired owner retirement policy required')
    authorize()
    path=root/'subscriptions.sqlite'
    if not path.is_file() or path.is_symlink():raise ValueError('Existing subscription ownership store required')
    info=path.stat()
    if info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:raise ValueError('Private ownership store required')
    with closing(sqlite3.connect(path,timeout=5)) as db:
        rows=db.execute('SELECT DISTINCT binding FROM reservations WHERE owner=?',(binding_sha,)).fetchall()
    if len(rows)!=1:raise ValueError('Existing unique retired binding required')
    binding=json.loads(rows[0][0])
    if digest(binding)!=binding_sha or binding['owner']!=owner:raise ValueError('Retirement owner/binding differs')
    lease=SubscriptionLease(root,binding,existing_only=True)
    try:
        authorize()
        receipt={'kind':'MQTT_SUBSCRIPTION_RETIREMENT_RECEIPT_V1','receiptId':secrets.token_hex(24),
            'bindingSHA256':binding_sha,'owner':owner,'authorizedBy':policy['authorizedBy'],
            'policySHA256':digest(policy),'retiredAtMs':time.time_ns()//1000000,
            'producerQuiescenceAttested':True,'sourceRetirementAttested':True,
            'nativeSourceRetirementVerified':False,'sourceWritesIssued':0,'domainAdmission':False}
        with closing(sqlite3.connect(path,timeout=5)) as db,db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT broker,resource,binding FROM reservations WHERE owner=? ORDER BY broker,resource',(binding_sha,)).fetchall()
            if not rows or any(row[2]!=canonical(binding) for row in rows):raise ValueError('Retirement reservation drift')
            receipt['resources']=[{'authority':row[0],'resource':row[1]} for row in rows]
            db.execute('CREATE TABLE IF NOT EXISTS retirement_receipts(id TEXT PRIMARY KEY, binding TEXT NOT NULL, receipt TEXT NOT NULL)')
            db.execute('INSERT INTO retirement_receipts VALUES(?,?,?)',(receipt['receiptId'],binding_sha,canonical(receipt)))
            authorize()
            db.execute('DELETE FROM reservations WHERE owner=?',(binding_sha,))
        return receipt
    finally:lease.close()


def varint(value):
    if type(value) is not int or not 0<=value<=268435455:raise ValueError('MQTT variable integer range')
    result=bytearray()
    while True:
        b=value%128;value//=128;result.append(b|(128 if value else 0))
        if not value:return bytes(result)


def decode_varint(data, offset=0):
    value=0
    for i in range(4):
        if offset+i>=len(data):raise ValueError('Truncated MQTT integer')
        b=data[offset+i];value+=(b&127)*(128**i)
        if not b&128:
            if varint(value)!=data[offset:offset+i+1]:raise ValueError('Noncanonical MQTT integer')
            return value,offset+i+1
    raise ValueError('Overlong MQTT integer')


def text(value):
    raw=value.encode('utf-8')
    if not raw or len(raw)>65535 or '\x00' in value:raise ValueError('MQTT string range')
    return struct.pack('!H',len(raw))+raw


def packet(kind,body=b''):return bytes([kind])+varint(len(body))+body


def decode_publish(header,body,topics):
    qos=(header>>1)&3
    if header>>4!=3 or qos!=1:raise ValueError('Only QoS1 telemetry is supported')
    if len(body)<4:raise ValueError('Truncated publish')
    size=int.from_bytes(body[:2],'big');end=2+size
    if size==0 or end+2>len(body):raise ValueError('Missing exact topic/packet ID')
    topic=body[2:end].decode('utf-8');ident=int.from_bytes(body[end:end+2],'big')
    properties,offset=decode_varint(body,end+2);offset+=properties
    # Topic aliases and all optional properties are refused in this bounded profile.
    if properties or topic not in topics or not ident or offset>len(body):raise ValueError('Unbound publish/properties')
    payload=json.loads(body[offset:].decode('utf-8'))
    if not isinstance(payload,dict):raise ValueError('Object telemetry required')
    return topic,payload,bool(header&1),ident


def connect_body(spec):
    username=spec.get('username')
    if username is not None and (not isinstance(username,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',username)):raise ValueError('Bound CN username required')
    return text('MQTT')+bytes([5,0x82 if username else 2])+struct.pack('!H',spec['keepAlive'])+b'\x00'+text(spec['clientId'])+(text(username) if username else b'')


class MQTTConnectDenied(ValueError):
    def __init__(self,receipt):
        self.receipt=receipt
        super().__init__(f"Broker denied connection (reason {receipt['reasonCode']})")


class MQTTPublicationDenied(ValueError):
    def __init__(self,receipt):
        self.receipt=receipt
        super().__init__(f"Broker denied publication (reason {receipt['reasonCode']})")


class MQTTSubscriber:
    """Clean-session exact-topic subscriber. PUBACK follows application commit."""
    def __init__(self,spec):self.spec=spec;self.sock=None;self.buffer=bytearray();self.ping_at=None;self.mqtt_connected=False;self.tls_established=False;self.close_report=None

    def connect(self, *, subscribe=True):
        s=self.spec;url=urlsplit(s['url'])
        if url.scheme!='mqtts' or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('','/'):
            raise ValueError('Verified mqtts endpoint required')
        context=ssl.create_default_context(cafile=s['ca'])
        context.minimum_version=context.maximum_version=ssl.TLSVersion.TLSv1_3
        context.load_cert_chain(s['cert'],s['key']);context.load_verify_locations(cafile=s['crl'])
        context.verify_flags|=ssl.VERIFY_CRL_CHECK_LEAF
        raw=socket.create_connection((url.hostname,url.port or 8883),timeout=5)
        try:self.sock=context.wrap_socket(raw,server_hostname=url.hostname);self.tls_established=True
        except BaseException:raw.close();raise
        try:
            pin=hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
            if pin!=s['peerSHA256']:raise ValueError('MQTT peer leaf differs')
            self.tls={'version':self.sock.version(),'cipher':self.sock.cipher()[0],'peerSHA256':pin}
            self.sock.sendall(packet(0x10,connect_body(s)))
            kind,body=self.next_packet(5)
            if kind!=0x20 or len(body)<3 or body[0]!=0:raise ValueError('Expected clean MQTT5 CONNACK')
            properties,offset=decode_varint(body,2)
            if offset+properties!=len(body):raise ValueError('Invalid CONNACK properties')
            if body[1]:raise MQTTConnectDenied({'clientId':s['clientId'],'reasonCode':body[1],'rawCONNACKBodyHex':body.hex()})
            self.mqtt_connected=True
            if subscribe:
                body=b'\x00\x01\x00'+b''.join(text(t)+b'\x09' for t in s['topics'])
                self.sock.sendall(packet(0x82,body));kind,body=self.next_packet(5)
                if kind!=0x90 or body!=b'\x00\x01\x00'+b'\x01'*len(s['topics']):raise ValueError('Exact QoS1 SUBACK required')
            self.last_io=time.monotonic();self.sock.settimeout(.2)
        except BaseException as error:self.close(graceful=isinstance(error,MQTTConnectDenied));raise

    def next_packet(self,timeout):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if len(self.buffer)>=2:
                try:size,offset=decode_varint(self.buffer,1)
                except ValueError:
                    if len(self.buffer)>=5:raise
                else:
                    if size>MAX_PACKET:raise ValueError('Oversize MQTT frame')
                    if len(self.buffer)>=offset+size:
                        kind=self.buffer[0];body=bytes(self.buffer[offset:offset+size]);del self.buffer[:offset+size]
                        return kind,body
            self.sock.settimeout(min(.2,max(.001,deadline-time.monotonic())))
            try:data=self.sock.recv(min(4096,MAX_PACKET+5-len(self.buffer)))
            except socket.timeout:continue
            if not data:raise ConnectionError('MQTT connection ended')
            self.buffer.extend(data)
            if len(self.buffer)>MAX_PACKET+5:raise ValueError('Oversize buffered MQTT frame')
        raise TimeoutError('MQTT packet deadline')

    def poll(self):
        now=time.monotonic()
        if self.ping_at is not None and now-self.ping_at>self.spec['keepAlive']:
            raise TimeoutError('MQTT ping response missing')
        if self.ping_at is None and now-self.last_io>=self.spec['keepAlive']/2:
            self.sock.sendall(packet(0xc0));self.ping_at=now
        try:kind,body=self.next_packet(.2)
        except TimeoutError:return None
        self.last_io=time.monotonic()
        if kind==0xd0 and body==b'':self.ping_at=None;return None
        if kind>>4==3:return decode_publish(kind,body,self.spec['topics'])
        raise ValueError('Unexpected MQTT packet; HOLD')

    def acknowledge(self,ident):self.sock.sendall(packet(0x40,struct.pack('!H',ident)+b'\x00\x00'))

    def close(self,*,graceful=True):
        sock,self.sock=self.sock,None
        if sock is None:return self.close_report
        report={'mode':('graceful' if self.mqtt_connected else 'tls_only') if graceful and (self.mqtt_connected or self.tls_established) else 'abort','mqttDisconnectSent':False,'tlsCloseNotifyComplete':False,'errors':[]}
        raw=None
        try:
            if graceful and (self.mqtt_connected or self.tls_established):
                try:
                    sock.settimeout(2)
                    if self.mqtt_connected:
                        sock.sendall(packet(0xe0,b'\x00\x00'))
                        report['mqttDisconnectSent']=True
                    raw=sock.unwrap()
                    report['tlsCloseNotifyComplete']=True
                except (OSError,ValueError) as e:report['errors'].append(type(e).__name__+': '+str(e))
            else:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
        finally:
            self.mqtt_connected=False;self.tls_established=False
            for connection in ([raw] if raw is not None else [])+[sock]:
                try:connection.close()
                except OSError as e:report['errors'].append(type(e).__name__+': '+str(e))
            self.close_report=report
        return report


class MQTTPublisher(MQTTSubscriber):
    """Exact-topic non-retained QoS1 producer; no retry, outbox or Source authority."""
    def __init__(self,spec):
        super().__init__(spec)
        topics=spec.get('topics')
        if (not isinstance(topics,list) or not 1<=len(topics)<=64 or len(set(topics))!=len(topics)
            or any(not isinstance(t,str) or not t or len(t.encode())>192 or any(c in t for c in ('+','#','\x00','\n','\r',' ')) for t in topics)):
            raise ValueError('Exact bounded producer topics required')
        self.packet_id=0
    def connect(self):
        super().connect(subscribe=False)
    def publish_json(self,topic,payload):
        if not self.sock or topic not in self.spec['topics'] or not isinstance(payload,dict):raise ValueError('Connected exact-topic JSON producer required')
        raw=json.dumps(payload,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        if len(raw)>16384 or self.packet_id>=65535:raise ValueError('Bounded payload/session packet budget required')
        self.packet_id+=1;ident=self.packet_id
        try:
            self.sock.sendall(packet(0x32,text(topic)+struct.pack('!H',ident)+b'\x00'+raw))
            kind,body=self.next_packet(5)
            if kind!=0x40 or len(body)<2 or int.from_bytes(body[:2],'big')!=ident:raise ValueError('Exact PUBACK required')
            reason=body[2] if len(body)>=3 else 0
            if len(body)>3:
                properties,offset=decode_varint(body,3)
                if properties or offset!=len(body):raise ValueError('Unsupported PUBACK properties')
            receipt={'topic':topic,'packetId':ident,'reasonCode':reason}
            if reason not in (0,16):
                raise MQTTPublicationDenied(dict(receipt,clientId=self.spec.get('clientId'),rawPUBACKBodyHex=body.hex()))
            self.last_io=time.monotonic()
            return receipt
        except BaseException as error:
            self.close(graceful=isinstance(error,MQTTPublicationDenied));raise
