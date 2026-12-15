import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
BASH='/opt/homebrew/bin/bash' if Path('/opt/homebrew/bin/bash').is_file() else '/bin/bash'

class ProviderTests(unittest.TestCase):
    def shell(self,root,values):
        env={**os.environ,'CI_DIR':str(ROOT),'BACNET_ENABLED':'true','BACNET_REPO_DIR':str(root),'BACNET_MCP_URL':'','DRY_RUN':'true',**values}
        return subprocess.run([BASH,'-c','source "$CI_DIR/scripts/lib/bacnet-provider.sh"; bacnet_prepare || exit $?; echo "$BACNET_CONNECTION_STATE"'],env=env,text=True,capture_output=True)
    def fixture(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);root=Path(t.name)
        p=root/'integration/realityengine/universe.py';p.parent.mkdir(parents=True);p.write_text('print("{}")\n');return root
    def test_registration_without_endpoint_does_not_claim_running(self):
        r=self.shell(self.fixture(),{});self.assertEqual(r.returncode,0,r.stderr);self.assertIn('REGISTERED_NOT_RUNNING',r.stdout)
    def test_missing_provider_contract_refused(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);r=self.shell(Path(t.name),{});self.assertNotEqual(r.returncode,0)
    def test_disabled_does_not_inspect_foreign_provider(self):
        r=self.shell('/does/not/exist',{'BACNET_ENABLED':'false'});self.assertEqual(r.returncode,0)
    def test_template_has_separate_control_and_source_truth(self):
        d=json.loads((ROOT/'config/integrations.example.json').read_text());p=next(x for x in d['integrations'] if x['id']=='bacnet-agent-control')
        self.assertFalse(p['enabled']);self.assertFalse(p['nativeSourceDeliveryVerified']);self.assertFalse(p['actuationVerified']);self.assertEqual(p['allowedTools'],[])
        self.assertEqual(p['sourceTransport'],'BACnet/SC')
    def test_cli_has_explicit_selection_repo_and_endpoint(self):
        s=(ROOT/'startUniverse.sh').read_text()
        for flag in ['--bacnet)','--bacnet-repo=*)','--bacnet-url=*)','--no-bacnet)']:self.assertIn(flag,s)
        self.assertIn('registry_set_service "bacnet-agent-control" "$BACNET_MCP_URL"',s)
    def test_disabled_managed_config_never_launches(self):
        env={**os.environ,'CI_DIR':str(ROOT),'BACNET_ENABLED':'false','BACNET_MANAGED_CONFIG':'/does/not/exist'}
        r=subprocess.run([BASH,'-c','source "$CI_DIR/scripts/lib/bacnet-provider.sh"; bacnet_start_managed'],env=env,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)

    def test_unowned_stop_does_not_signal_a_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={**os.environ,'CI_DIR':str(ROOT),'BACNET_OWNERSHIP_FILE':str(Path(tmp)/'absent.json')}
            r=subprocess.run([BASH,'-c','source "$CI_DIR/scripts/lib/bacnet-provider.sh"; bacnet_stop_managed'],env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)

    def test_explicit_managed_flag_and_pre_engine_stop_order(self):
        start=(ROOT/'startUniverse.sh').read_text();stop=(ROOT/'stopUniverse.sh').read_text()
        self.assertIn('--bacnet-managed-config=*)',start)
        self.assertIn('bacnet_start_managed || die',start)
        self.assertLess(stop.index('  bacnet_stop_managed || fail'),stop.index('  stop_all_engines',stop.index('# ── Full teardown')))

    def test_real_fork_descriptor(self):
        candidates=([Path(os.environ['BACNET_REPO_DIR'])] if os.environ.get('BACNET_REPO_DIR') else [])
        candidates += [ROOT.parent/'localBACnetStack',ROOT.parent/'localBACnetSstack']
        repo=next((p for p in candidates if (p/'integration/realityengine/universe.py').is_file()),None)
        if repo is None:self.skipTest('Provider fork not installed on this runner')
        r=subprocess.run(['python3',str(repo/'integration/realityengine/universe.py'),'describe'],text=True,capture_output=True,check=True)
        d=json.loads(r.stdout);self.assertEqual(d['role'],'BEHIND_THE_METER_SIMULATED_PLANT_AND_BACNET_SOURCE_PROVIDER');self.assertFalse(d['nativeBACnetVerified'])

if __name__=='__main__':unittest.main()
