"""Offline operating controls; no broker, universe or production identity changes."""
from contextlib import closing
import copy
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import energy_mqtt_operations as op
import re_pki


def pin(value):return hashlib.sha256(value.encode()).hexdigest()


def profile():
    return {'kind':'ENERGY_MQTT_OPERATING_PROFILE_V1','deploymentId':'fixture-deployment',
        'issuer':{'authorityId':'fixture-issuer','caSHA256':pin('ca'),'namePolicy':'UNIQUE_ACTIVE_CN_PER_ROLE'},
        'appointments':{'identityAuthority':'fixture-issuer','securityReviewer':'fixture-reviewer','operator':'fixture-operator','onCall':'fixture-oncall'},
        'broker':{'url':'mqtts://localhost:8883','serverCertificateSHA256':pin('server')},
        'principals':[{'id':role,'cn':role+'-epoch1','certificateSHA256':pin(role),'role':role,'owner':'owner','session':'session','sourceIds':['pcc.power']} for role in ('producer','collector','observer')],
        'certificatePolicy':{'renewBeforeSeconds':86400,'maxLeafLifetimeSeconds':31*86400,'crlMaxAgeSeconds':86400},
        'monitoring':{'statusMaxAgeMs':5000,'futureClockToleranceMs':100}}


class OperatingControls(unittest.TestCase):
    def test_exact_deterministic_default_deny_acl(self):
        p=profile();text=op.acl(p)
        self.assertIn('user producer-epoch1\ntopic write re/energy/v004/owner/session/telemetry/pcc.power',text)
        self.assertIn('user collector-epoch1\ntopic read re/energy/v004/owner/session/telemetry/pcc.power',text)
        self.assertNotIn('readwrite',text);self.assertNotIn('#\n',text)
        p['principals'].reverse();self.assertEqual(op.acl(p),text)

    def test_acl_injection_and_wildcard_refused(self):
        for key,value in [('cn','known\ntopic readwrite #'),('sourceIds',['+']),('owner','other/#')]:
            p=profile();p['principals'][0][key]=value
            with self.assertRaises(ValueError):op.acl(p)

    def test_duplicate_cn_identity_pin_and_unappointed_role_refused(self):
        for key in ('cn','id','certificateSHA256'):
            p=profile();p['principals'][1][key]=p['principals'][0][key]
            with self.assertRaises(ValueError):op.validate(p)
        p=profile();p['appointments']['operator']='UNASSIGNED'
        with self.assertRaises(ValueError):op.validate(p)

    def test_unjoined_source_scope_refused(self):
        p=profile();p['principals'][0]['session']='other-session'
        with self.assertRaises(ValueError):op.validate(p)

    def test_metric_is_health_only_and_bounded(self):
        self.assertIn(' 0\n',op.metrics({'deploymentId':'fixture','healthy':False}))
        with self.assertRaises(ValueError):op.metrics({'deploymentId':'bad\nmetric 1','healthy':True})

    def test_separate_reviewer_required(self):
        p=profile();p['appointments']['securityReviewer']=p['appointments']['operator']
        with self.assertRaises(ValueError):op.validate(p)

    def test_preparation_never_grants_permission_or_production_qualification(self):
        result=op.checklist(profile());self.assertFalse(result['runPermission']);self.assertFalse(result['productionQualified']);self.assertFalse(result['operationalAuthorityIssued'])

    def test_health_requires_live_control_and_fresh_ready_worker(self):
        now=10000;sample={'observedAtMs':now,'statusUpdatedAtMs':now,'controlResponded':True,'status':{'phase':'COLLECTING','ready':True,'workerAlive':True,'error':None}}
        self.assertTrue(op.health(profile(),sample,now_ms=now)['healthy'])
        for key,value in [('controlResponded',False),('observedAtMs',0),('statusUpdatedAtMs',now+1000)]:
            bad=copy.deepcopy(sample);bad[key]=value;self.assertFalse(op.health(profile(),bad,now_ms=now)['healthy'])
        for key,value in [('phase','HOLD'),('ready',False),('workerAlive',False),('error','delivery uncertain')]:
            bad=copy.deepcopy(sample);bad['status'][key]=value;self.assertFalse(op.health(profile(),bad,now_ms=now)['healthy'])

    def test_rotation_requires_new_cn_and_cannot_expand_scope(self):
        old=profile();new=copy.deepcopy(old);new['principals'][0].update(cn='producer-epoch2',certificateSHA256=pin('producer-next'))
        plan=op.rotation(old,new);self.assertEqual(plan['changedPrincipals'],['producer']);self.assertEqual(plan['commandsExecuted'],0);self.assertFalse(plan['runPermission'])
        for mutate in (lambda x:x['principals'][0].update(cn='producer-epoch1'),lambda x:x['principals'][0].update(sourceIds=['other.source']),lambda x:x['issuer'].update(caSHA256=pin('other-ca'))):
            bad=copy.deepcopy(new);mutate(bad)
            with self.assertRaises(ValueError):op.rotation(old,bad)

    def test_rotation_cannot_reassign_another_old_role_identity(self):
        old=profile();new=copy.deepcopy(old)
        new['principals'][0].update(cn=old['principals'][1]['cn'],certificateSHA256=pin('new-producer'))
        new['principals'][1].update(cn='collector-epoch2',certificateSHA256=pin('new-collector'))
        with self.assertRaises(ValueError):op.rotation(old,new)

    def test_malformed_status_and_profile_refused(self):
        with self.assertRaises(ValueError):op.health(profile(),{'observedAtMs':1,'statusUpdatedAtMs':1,'controlResponded':True,'status':None},now_ms=1)
        p=profile();p['broker']['url']=None
        with self.assertRaises(ValueError):op.validate(p)

    def test_prepare_refuses_source_repository_output(self):
        script=Path(__file__).resolve().parents[1]/'energy-mqtt-operations.py'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'.git').mkdir();config=root/'profile.json';config.write_text(json.dumps(profile()))
            result=subprocess.run([sys.executable,str(script),'prepare','--profile',str(config),'--output',str(root/'bundle')],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,2);self.assertFalse((root/'bundle').exists())

    def test_prepare_cli_and_duplicate_json_refusal(self):
        script=Path(__file__).resolve().parents[1]/'energy-mqtt-operations.py'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=root/'profile.json';config.write_text(json.dumps(profile()))
            args=[sys.executable,str(script),'prepare','--profile',str(config),'--output',str(root/'bundle')]
            result=subprocess.run(args,capture_output=True,text=True,timeout=10);self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertFalse(json.loads(result.stdout)['runPermission']);self.assertTrue((root/'bundle/acl').is_file())
            self.assertEqual(subprocess.run(args,capture_output=True,timeout=10).returncode,2)
            config.write_text('{"kind":"one","kind":"two"}')
            self.assertEqual(subprocess.run(args,capture_output=True,timeout=10).returncode,2)


class Certificates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        cls.env=patch.dict(os.environ,{'RE_PKI_DIR':str(cls.root/'pki'),'RE_PKI_LEAF_DAYS':'30'});cls.env.start()
        re_pki.init();re_pki.issue('mqtt-server','server',['localhost'],[],None)
        for name in ('producer-epoch1','collector-epoch1','observer-epoch1'):re_pki.issue(name,'client',[],[],None)
        def pem_pin(p):return hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(p).read_text())).hexdigest()
        cls.p=profile();server=re_pki.paths('mqtt-server');cls.p['issuer']['caSHA256']=pem_pin(server['ca']);cls.p['broker']['serverCertificateSHA256']=pem_pin(server['cert'])
        cls.material={'ca':server['ca'],'crl':server['crl'],'server':server['cert'],'clients':{},'issuerInventory':str(cls.root/'pki/ca/index.txt')}
        for principal in cls.p['principals']:
            cert=re_pki.paths(principal['cn'])['cert'];principal['certificateSHA256']=pem_pin(cert);cls.material['clients'][principal['id']]=cert

    @classmethod
    def tearDownClass(cls):cls.env.stop();cls.tmp.cleanup()

    def test_real_offline_chain_purpose_cn_and_pin_verification(self):
        result=op.inspect_certificates(self.p,self.material,now_ms=time.time_ns()//1000000)
        self.assertEqual(len(result['certificates']),4);self.assertFalse(result['productionQualified']);self.assertFalse(result['wireRevocationVerified'])

    def test_pin_cn_hostname_and_lifetime_substitution_refused(self):
        for mutate in (lambda p:p['principals'][0].update(certificateSHA256=pin('wrong')),
                       lambda p:p['principals'][0].update(cn='different-cn'),
                       lambda p:p['broker'].update(url='mqtts://wrong.invalid:8883'),
                       lambda p:p['certificatePolicy'].update(maxLeafLifetimeSeconds=2*86400)):
            p=copy.deepcopy(self.p);mutate(p)
            with self.assertRaises(ValueError):op.inspect_certificates(p,self.material,now_ms=time.time_ns()//1000000)

    def test_expired_crl_and_future_certificate_time_refused(self):
        with self.assertRaises(ValueError):op.inspect_certificates(self.p,self.material,now_ms=(time.time_ns()//1000000)+40*86400000)

    def test_stale_but_not_expired_crl_is_refused(self):
        p=copy.deepcopy(self.p);p['certificatePolicy']['crlMaxAgeSeconds']=1
        with self.assertRaisesRegex(ValueError,'CRL expired, future-dated or too old'):
            op.inspect_certificates(p,self.material,now_ms=time.time_ns()//1000000+5000)

    def test_client_role_cannot_use_server_only_certificate(self):
        re_pki.issue('server-only-role','server',['localhost'],[],None)
        p=copy.deepcopy(self.p);material=copy.deepcopy(self.material);cert=re_pki.paths('server-only-role')['cert']
        p['principals'][0].update(cn='server-only-role',certificateSHA256=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(cert).read_text())).hexdigest())
        material['clients']['producer']=cert
        with self.assertRaisesRegex(ValueError,'verification failed'):op.inspect_certificates(p,material,now_ms=time.time_ns()//1000000)

    def test_duplicate_active_cn_in_issuer_inventory_refused(self):
        material=copy.deepcopy(self.material);original=Path(material['issuerInventory']).read_text()
        line=next(s for s in original.splitlines() if '/CN=producer-epoch1' in s)
        fields=line.split('\t');fields[3]='DEADBEEF'
        extra=self.root/'duplicate-index.txt';extra.write_text(original+'\t'.join(fields)+'\n');material['issuerInventory']=str(extra)
        with self.assertRaisesRegex(ValueError,'one exact active'):op.inspect_certificates(self.p,material,now_ms=time.time_ns()//1000000)

    def test_revoked_client_is_refused(self):
        re_pki.issue('revoked-producer','client',[],[],None);p=copy.deepcopy(self.p);material=copy.deepcopy(self.material)
        cert=re_pki.paths('revoked-producer')['cert'];p['principals'][0].update(cn='revoked-producer',certificateSHA256=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(cert).read_text())).hexdigest());material['clients']['producer']=cert
        re_pki.revoke('revoked-producer')
        with self.assertRaises(ValueError):op.inspect_certificates(p,material,now_ms=time.time_ns()//1000000)


if __name__=='__main__':unittest.main()
