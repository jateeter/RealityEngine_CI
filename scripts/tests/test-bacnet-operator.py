"""Operator ownership/plumbing boundaries; not native BACnet qualification."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

CI=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(CI/'scripts/lib'))
spec=importlib.util.spec_from_file_location('operator_launch',CI/'scripts/lib/bacnet_universe.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class OperatorTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.receipt=self.root/'ownership'/'provider.json';self.receipt.parent.mkdir(mode=0o700)
        self.owner='test-owner';self.nonce='test-session'
        self.metadata={'kind':'OWNED_BACNET_OPERATOR','ownerId':self.owner,'nonce':self.nonce,'socket':'unused'}
        self.write(self.state/'operator.json',self.metadata)
        self.record={'kind':'UNIVERSE_OWNED_TEST_ONLY_BACNET_PROVIDER','phase':'READY','ownerId':self.owner,
                     'stateDirectory':str(self.state),'operatorSessionSHA256':hashlib.sha256(self.nonce.encode()).hexdigest()}
        self.write(self.receipt,self.record)

    def write(self,path,value):path.write_text(json.dumps(value));path.chmod(0o600)

    def test_foreign_session_is_refused_before_stop_request(self):
        self.record['operatorSessionSHA256']='0'*64;self.write(self.receipt,self.record)
        with patch.object(module.OPERATOR,'request') as request:
            with self.assertRaisesRegex(ValueError,'foreign replacement'):module.stop(self.receipt)
            request.assert_not_called()

    def test_missing_receipt_does_not_contact_external_provider(self):
        with patch.object(module.OPERATOR,'request') as request:
            self.assertFalse(module.stop(self.receipt.parent/'missing.json')['stopped']);request.assert_not_called()

    def test_stop_requires_matching_session_retirement_not_socket_disappearance(self):
        self.write(self.state/'operator-stop.json',{'ownerId':self.owner,'sessionSHA256':'0'*64,'sourceRetirementConfirmed':True})
        with patch.object(module.OPERATOR,'request',return_value={'ok':True}):
            with self.assertRaises(TimeoutError):module.stop(self.receipt,timeout=.01)
        self.assertEqual(json.loads(self.receipt.read_text())['phase'],'READY')

    def config(self):
        return {'kind':'TEST_ONLY_MANAGED_BACNET_PROVIDER_CONFIG','syntheticOnly':True,
                'nativePeScope':'OWNED_ISOLATED_NATIVE_PE_ONLY','repo':'fixture','build':'fixture',
                'machines':'fixture','manifest':{},'state':str(self.state),'openssl':'fixture',
                'peUrl':'https://fixture.invalid','pePin':'0'*64,'peer':'1'*64,
                'adapter':{},'control':{},'create':False,'owner':self.owner}

    def test_live_operator_cannot_be_adopted_or_replaced(self):
        cfg=self.root/'config.json';self.write(cfg,self.config());self.record['phase']='STOPPED';self.write(self.receipt,self.record)
        with patch.object(module.OPERATOR,'request',return_value={'status':{'ready':True}}),patch.object(module.subprocess,'Popen') as child:
            with self.assertRaisesRegex(ValueError,'already owns'):module.start(cfg,self.receipt)
            child.assert_not_called()

    def test_scope_owner_private_file_and_repo_state_checks(self):
        cfg=self.root/'config.json';self.write(cfg,self.config());module.OPERATOR.load_config(cfg)
        for field,value in [('controlProfile','UNREVIEWED'),('nativePeScope','ACCEPTED_DOMAIN'),('owner',None),('state',str(CI/'runtime-test-state'))]:
            bad=self.config();bad[field]=value;self.write(cfg,bad)
            with self.assertRaises(ValueError):module.OPERATOR.load_config(cfg)
        self.write(cfg,self.config());cfg.chmod(0o644)
        with self.assertRaises(ValueError):module.OPERATOR.load_config(cfg)


if __name__=='__main__':unittest.main()
