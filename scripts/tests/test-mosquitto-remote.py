#!/usr/bin/env python3
"""No network: remote collector command safety, authentication and scope refusals."""
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
p=Path(__file__).resolve().parents[1]/'collect-mosquitto-remote.py';s=importlib.util.spec_from_file_location('remote_inventory',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.approved={'image':'ghcr.io/jateeter/ei-mosquitto@sha256:'+'1'*64,'imageID':'sha256:'+'2'*64}
        self.report={'kind':'V004_SCOPED_MOSQUITTO_RETIREMENT_INVENTORY','hostId':'mac-studio','collectionChallenge':'a'*64,
            'collectorSHA256':hashlib.sha256((m.ROOT/'scripts/inventory-mosquitto-retirement.py').read_bytes()).hexdigest(),
            'capturedAt':datetime.now(timezone.utc).isoformat(),'binding':self.approved,'servicesModified':False,'imagesDeleted':False,'v003':'CLOSED_UNCHANGED','milestone':'release-v0.0.4',
            'dockerInspectionDeferred':False,'hostProcessInspectionComplete':True,'commonBrokerListeners':{'status':'READ_COMPLETE','listeners':[]},
            'hostNativeMosquittoProcesses':[],'unqualifiedRunningBrokerIds':[],'activeOldBaseReferences':[],'unreviewedOtherImageReferences':[],
            'dockerContexts':[{'context':'default','status':'READ_COMPLETE','containers':[]}],'sourceRepositories':[{'repo':'RealityEngine_CI','status':'READ_COMPLETE'}],'observedScopesClear':True}
        self.trace='debug1: Server host key: ssh-ed25519 SHA256:FixturePublicHostKey\nAuthenticated to Johns-Mac-Studio.local using publickey.\n'
    def run_capture(self,stdout=None,stderr=None,code=0):
        with patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],code,stdout if stdout is not None else json.dumps(self.report),stderr if stderr is not None else self.trace)) as run:
            result=m.collect('johnt@Johns-Mac-Studio.local','/Users/johnt/workspace/GitHub','mac-studio','a'*64,self.approved)
            return result,run.call_args
    def test_existing_strict_trust_and_json_stdin_no_remote_write(self):
        result,called=self.run_capture();self.assertTrue(result['observedHostScopeClear']);self.assertFalse(result['remoteFilesWritten']);self.assertFalse(result['standaloneHostSignature'])
        command=called.args[0];self.assertIn('StrictHostKeyChecking=yes',command);self.assertIn('BatchMode=yes',command);self.assertNotIn('shell',called.kwargs)
        payload=json.loads(called.kwargs['input']);self.assertEqual(payload['hostId'],'mac-studio');self.assertNotIn('accept-new',' '.join(command))
    def test_auth_failure_and_timeout_are_open_not_absent_broker(self):
        result,_=self.run_capture(code=255,stderr='Permission denied');self.assertFalse(result['observedHostScopeClear']);self.assertIn('OPEN_',result['status'])
        with patch.object(m.subprocess,'run',side_effect=subprocess.TimeoutExpired('ssh',240)):
            result=m.collect('studio','/workspace','mac-studio','a'*64,self.approved);self.assertEqual(result['status'],'OPEN_SSH_OR_INVENTORY_TIMEOUT')
    def test_binding_tampering_and_missing_trust_transcript_refused(self):
        for field,value in [('hostId','foreign'),('collectionChallenge','b'*64),('servicesModified',True)]:
            report=dict(self.report,**{field:value});result,_=self.run_capture(stdout=json.dumps(report));self.assertFalse(result['observedHostScopeClear'])
        result,_=self.run_capture(stderr='');self.assertEqual(result['status'],'OPEN_SSH_TRUST_EVIDENCE_INCOMPLETE')
    def test_incomplete_detail_cannot_hide_behind_clear_boolean(self):
        self.report['dockerContexts']=[];result,_=self.run_capture();self.assertFalse(result['observedHostScopeClear']);self.assertEqual(result['inspectionDisposition'],'OPEN_INCOMPLETE_INSPECTION')
    def test_target_option_injection_never_invokes_ssh(self):
        with patch.object(m.subprocess,'run') as run:
            for target in ['-oProxyCommand=evil','studio;touch bad','studio\nother']:
                with self.assertRaises(ValueError):m.collect(target,'/workspace','mac-studio','a'*64,self.approved)
            run.assert_not_called()

if __name__=='__main__':unittest.main()
