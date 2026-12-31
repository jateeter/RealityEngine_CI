#!/usr/bin/env python3
"""Signed inventory accounting tests; fixture keys have no production authority."""
import copy
from datetime import datetime,timezone,timedelta
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from mosquitto_fleet import aggregate,load_policy,strict_json

OPENSSL=shutil.which('openssl')
class FleetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not OPENSSL:raise RuntimeError('Established OpenSSL implementation required')
        cls.folder=tempfile.TemporaryDirectory(prefix='fleet-fixture-key-');cls.key=Path(cls.folder.name)/'fixture.key';cls.public=Path(cls.folder.name)/'public.pem'
        subprocess.run([OPENSSL,'genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:secp384r1','-out',str(cls.key)],check=True,capture_output=True)
        subprocess.run([OPENSSL,'pkey','-in',str(cls.key),'-pubout','-out',str(cls.public)],check=True,capture_output=True)
        cls.pin=hashlib.sha256(subprocess.check_output([OPENSSL,'pkey','-pubin','-in',str(cls.public),'-outform','DER'])).hexdigest()
    @classmethod
    def tearDownClass(cls):cls.folder.cleanup()
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(prefix='fleet-receipts-');self.root=Path(self.folder.name);self.addCleanup(self.folder.cleanup)
        self.now=datetime.now(timezone.utc)
        self.approved={'image':'ghcr.io/jateeter/ei-mosquitto@sha256:'+'1'*64,'imageID':'sha256:'+'2'*64}
        self.host={'id':'host-one','owner':'fixture-operator','publicKey':str(self.public),'publicKeySHA256':self.pin,'requiredDockerContexts':['desktop-linux'],'requiredRepositories':['RealityEngine_CI']}
        self.policy={'kind':'MOSQUITTO_FLEET_SCOPE_V1','enabled':True,'authorizedBy':'fixture-owner','challenge':'a'*64,'maxAgeSeconds':300,'hosts':[self.host]}
        self.report={'kind':'V004_SCOPED_MOSQUITTO_RETIREMENT_INVENTORY','hostId':'host-one','collectionChallenge':'a'*64,
            'capturedAt':self.now.isoformat(),'binding':self.approved,'servicesModified':False,'imagesDeleted':False,
            'v003':'CLOSED_UNCHANGED','milestone':'release-v0.0.4','dockerInspectionDeferred':False,
            'hostProcessInspectionComplete':True,'commonBrokerListeners':{'status':'READ_COMPLETE','listeners':[]},
            'hostNativeMosquittoProcesses':[],'unqualifiedRunningBrokerIds':[],'activeOldBaseReferences':[],'unreviewedOtherImageReferences':[],
            'dockerContexts':[{'context':'desktop-linux','status':'READ_COMPLETE','containers':[]}],
            'sourceRepositories':[{'repo':'RealityEngine_CI','status':'READ_COMPLETE','oldBaseReferences':[],'otherMosquittoImageReferences':[]}],
            'observedScopesClear':True}
    def sign(self,report=None):
        path=self.root/'host-one.json';path.write_text(json.dumps(self.report if report is None else report))
        subprocess.run([OPENSSL,'dgst','-sha384','-sign',str(self.key),'-out',str(self.root/'host-one.sig'),str(path)],check=True,capture_output=True)
    def result(self):return aggregate(self.policy,self.root,self.approved,openssl=OPENSSL,now=self.now)
    def test_real_signature_and_bounded_clear_not_unknown_fleet(self):
        self.sign();result=self.result();self.assertTrue(result['declaredRosterObservedClear']);self.assertEqual(result['unregisteredOrUndeclaredFleetRetirement'],'OPEN_UNVERIFIED');self.assertFalse(result['productionReplacementAuthorized'])
    def test_missing_host_and_empty_roster_policy_never_clear(self):
        self.assertFalse(self.result()['declaredRosterObservedClear'])
        p=self.root/'policy';self.policy['hosts']=[];p.write_text(json.dumps(self.policy));p.chmod(0o600)
        with self.assertRaises(ValueError):load_policy(p)
    def test_modified_inventory_or_wrong_public_key_pin_refused(self):
        self.sign();(self.root/'host-one.json').write_text(json.dumps(dict(self.report,hostId='substituted')))
        self.assertFalse(self.result()['declaredRosterObservedClear'])
        self.sign();self.host['publicKeySHA256']='0'*64;self.assertFalse(self.result()['declaredRosterObservedClear'])
    def test_identity_challenge_image_and_release_binding(self):
        for field,value in [('hostId','other-host'),('collectionChallenge','b'*64),('servicesModified',True),('v003','REOPENED')]:
            with self.subTest(field=field):self.sign(dict(self.report,**{field:value}));self.assertFalse(self.result()['declaredRosterObservedClear'])
        changed=copy.deepcopy(self.report);changed['binding']['imageID']='sha256:'+'3'*64;self.sign(changed);self.assertFalse(self.result()['declaredRosterObservedClear'])
    def test_stale_future_or_missing_clock_refused(self):
        for stamp in [(self.now-timedelta(seconds=301)).isoformat(),(self.now+timedelta(seconds=1)).isoformat(),'2026-01-01T00:00:00']:
            self.sign(dict(self.report,capturedAt=stamp));self.assertFalse(self.result()['declaredRosterObservedClear'])
    def test_incomplete_docker_source_or_process_inspection_stays_open(self):
        for change in [{'dockerContexts':[]},{'dockerInspectionDeferred':True},{'sourceRepositories':[]},{'hostProcessInspectionComplete':False}]:
            self.sign(dict(self.report,**change));self.assertEqual(self.result()['hosts'][0]['status'],'OPEN_INCOMPLETE_INSPECTION')
    def test_nested_findings_override_false_clear_summary(self):
        value=copy.deepcopy(self.report);value['dockerContexts'][0]['containers']=[{'imageReference':'renamed','processNames':['mosquitto'],'status':'running','imageID':'sha256:'+'4'*64,'classification':'NOT_IDENTIFIED_AS_MOSQUITTO'}]
        self.sign(value);self.assertEqual(self.result()['hosts'][0]['status'],'OPEN_REPLACEMENT_OR_REVIEW_REQUIRED')
        value=copy.deepcopy(self.report);value['sourceRepositories'][0]['oldBaseReferences']=[{'kind':'ACTIVE_REFERENCE_REQUIRES_REVIEW'}]
        self.sign(value);self.assertFalse(self.result()['declaredRosterObservedClear'])
    def test_valid_pinned_container_and_historical_stopped_image(self):
        self.report['dockerContexts'][0]['containers']=[{'imageReference':'mosquitto','imageID':self.approved['imageID'],'status':'running','classification':'QUALIFIED_IMAGE'}, {'imageReference':'old-mosquitto','imageID':'sha256:'+'4'*64,'status':'exited','classification':'OLD_OR_UNQUALIFIED_STOPPED_IMAGE_PRESERVED'}]
        self.sign();self.assertTrue(self.result()['declaredRosterObservedClear'])
    def test_duplicate_fields_scopes_and_symlinks_refused(self):
        with self.assertRaises(ValueError):strict_json('{"a":1,"a":2}')
        value=copy.deepcopy(self.report);value['dockerContexts']*=2;self.sign(value);self.assertFalse(self.result()['declaredRosterObservedClear'])
        self.sign();path=self.root/'host-one.json';path.rename(self.root/'other.json');path.symlink_to(self.root/'other.json');self.assertFalse(self.result()['declaredRosterObservedClear'])
    def test_private_enabled_policy_with_unique_host_scope(self):
        p=self.root/'policy';p.write_text(json.dumps(self.policy));p.chmod(0o600);self.assertEqual(load_policy(p),self.policy)
        p.chmod(0o644)
        with self.assertRaises(ValueError):load_policy(p)
        p.chmod(0o600);self.policy['hosts']*=2;p.write_text(json.dumps(self.policy))
        with self.assertRaises(ValueError):load_policy(p)
    def test_malformed_host_does_not_prevent_other_host_results(self):
        second=dict(self.host,id='host-two');self.policy['hosts'].append(second)
        for report in [[],dict(self.report,binding=None),dict(self.report,commonBrokerListeners=[]),
                       dict(self.report,dockerContexts=[{'context':'desktop-linux','status':'READ_COMPLETE','containers':[None]}])]:
            self.sign(report)
            result=self.result()
            self.assertEqual(result['hosts'][0]['status'],'OPEN_INVALID_OR_UNTRUSTED_INVENTORY')
            self.assertEqual(result['hosts'][1]['status'],'OPEN_MISSING_SIGNED_INVENTORY')
            self.assertFalse(result['declaredRosterObservedClear'])
    def test_missing_finding_lists_not_silently_clear(self):
        del self.report['hostNativeMosquittoProcesses'];self.sign();self.assertFalse(self.result()['declaredRosterObservedClear'])

if __name__=='__main__':unittest.main()
