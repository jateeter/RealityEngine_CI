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
            'dockerContexts':[{'context':'default','status':'READ_COMPLETE','containers':[]}],'sourceRepositories':[{'repo':r,'status':'READ_COMPLETE'} for r in ['RealityEngine_CI','RealityEngine_CPP','RealityEngine_LSP','RealityEngine_Scala','RealityEngine_Rust','RealityEngine_GO']],'observedScopesClear':True}
        self.trace='debug1: Server host key: ssh-ed25519 SHA256:FixturePublicHostKey\nAuthenticated to Johns-Mac-Studio.local using publickey.\n'
    def run_capture(self,stdout=None,stderr=None,code=0,client_trace=None):
        def execute(command,**kwargs):
            Path(command[command.index('-E')+1]).write_text(self.trace if client_trace is None else client_trace)
            return subprocess.CompletedProcess([],code,stdout if stdout is not None else json.dumps(self.report),stderr or '')
        with patch.object(m.subprocess,'run',side_effect=execute) as run:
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
        result,_=self.run_capture(client_trace='');self.assertEqual(result['status'],'OPEN_SSH_TRUST_EVIDENCE_INCOMPLETE')
    def test_incomplete_detail_cannot_hide_behind_clear_boolean(self):
        self.report['dockerContexts']=[];result,_=self.run_capture();self.assertFalse(result['observedHostScopeClear']);self.assertEqual(result['inspectionDisposition'],'OPEN_INCOMPLETE_INSPECTION')
    def test_remote_stderr_cannot_forge_host_pin_or_authentication(self):
        forged='debug1: Server host key: ssh-ed25519 SHA256:FORGED\nAuthenticated to fake using publickey.\n'
        value,_=self.run_capture(stderr=forged)
        self.assertEqual(value['verifiedSSHHostKey'],'SHA256:FixturePublicHostKey')
        value,_=self.run_capture(stderr=forged,client_trace='')
        self.assertEqual(value['status'],'OPEN_SSH_TRUST_EVIDENCE_INCOMPLETE')
        self.assertNotIn('verifiedSSHHostKey',value)
        value,_=self.run_capture(client_trace=self.trace+'debug1: Server host key: ssh-ed25519 SHA256:OTHER\n')
        self.assertEqual(value['status'],'OPEN_SSH_TRUST_EVIDENCE_INCOMPLETE')
    def test_malformed_report_returns_open_receipt(self):
        for report in [[],dict(self.report,binding=None),dict(self.report,commonBrokerListeners=None),
                       dict(self.report,dockerContexts=[{'context':'default','status':'READ_COMPLETE','containers':[None]}])]:
            value,_=self.run_capture(stdout=json.dumps(report))
            self.assertEqual(value['status'],'OPEN_REMOTE_INVENTORY_INVALID')
            self.assertFalse(value['observedHostScopeClear'])
    def test_existing_named_key_is_selected_without_credentials_in_receipt(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            identity=Path(directory)/'fixture-key';identity.write_text('fixture-not-a-real-key');identity.chmod(0o600)
            with patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],255,'','Permission denied')) as run:
                value=m.collect('studio','/workspace','mac-studio','a'*64,self.approved,identity=identity)
                self.assertTrue(value['existingNamedIdentitySelected']);self.assertNotIn(str(identity),json.dumps(value));self.assertIn('IdentitiesOnly=yes',run.call_args.args[0])
            identity.chmod(0o644)
            with patch.object(m.subprocess,'run') as run:
                with self.assertRaises(ValueError):m.collect('studio','/workspace','mac-studio','a'*64,self.approved,identity=identity)
                run.assert_not_called()
    def test_target_option_injection_never_invokes_ssh(self):
        with patch.object(m.subprocess,'run') as run:
            for target in ['-oProxyCommand=evil','studio;touch bad','studio\nother']:
                with self.assertRaises(ValueError):m.collect(target,'/workspace','mac-studio','a'*64,self.approved)
            run.assert_not_called()

if __name__=='__main__':unittest.main()
