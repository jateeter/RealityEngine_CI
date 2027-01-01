#!/usr/bin/env python3
"""Native C state-machine regression, no broker, production keys or Docker."""
import ctypes
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
ROOT=Path(__file__).resolve().parents[2]
PIN='a'*64
class Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build=tempfile.TemporaryDirectory();root=Path(cls.build.name)
        (root/'clock.c').write_text('#include <time.h>\nstatic time_t now=1700000000;\ntime_t sg_test_now(void){return now;}\nvoid set_now(long v){now=v;}\n')
        subprocess.run(['cc','-Wall','-Wextra','-Werror','-std=c11','-shared','-fPIC','-pthread','-DSG_TEST_CLOCK',str(ROOT/'plugins/mqtt-session-gate/session_gate.c'),str(root/'clock.c'),'-o',str(root/'gate.so')],check=True)
        cls.lib=ctypes.CDLL(str(root/'gate.so'));cls.lib.sg_open.argtypes=[ctypes.c_char_p,ctypes.c_char_p];cls.lib.sg_open.restype=ctypes.c_void_p
        cls.lib.sg_close.argtypes=[ctypes.c_void_p];cls.lib.sg_admit.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_size_t]
        cls.lib.sg_release.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int];cls.lib.sg_active.argtypes=[ctypes.c_void_p,ctypes.c_size_t];cls.lib.sg_expire.argtypes=[ctypes.c_void_p,ctypes.c_char_p];cls.lib.set_now.argtypes=[ctypes.c_long]
    @classmethod
    def tearDownClass(cls):cls.build.cleanup()
    def setUp(self):
        self.lib.set_now(1700000000);self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup);self.root=Path(self.folder.name);self.root.chmod(0o700)
        self.policy=self.root/'policy';self.journal=self.root/'journal';self.g=None;self.write()
        self.addCleanup(self.close)
    def write(self,gen=1,prev=0,op='approve1',expiry=1700000600,extra=''):
        self.policy.write_text(f'EI_MQTT_SESSION_POLICY_V1\tdeployment\t{expiry}\nproducer\tproducer.primary\t{PIN}\t{gen}\t{prev}\t{op}\tprimary\n'+extra);self.policy.chmod(0o600)
    def open(self):self.g=self.lib.sg_open(os.fsencode(self.policy),os.fsencode(self.journal));return self.g
    def close(self):
        if self.g:self.lib.sg_close(self.g);self.g=None
    def admit(self,cn='producer',pin=PIN,ident='producer.primary',token=100):return self.lib.sg_admit(self.g,cn.encode(),pin.encode(),ident.encode(),token)
    def test_exact_pin_cn_id_admission_is_durable(self):
        self.assertTrue(self.open());self.assertEqual(self.admit(),0);self.assertIn('\tADMIT\n',self.journal.read_text());self.assertEqual(self.lib.sg_active(self.g,100),0)
    def test_cross_principal_unknown_id_or_leaf_cannot_consume_grant(self):
        self.open()
        for kw in [{'cn':'collector'},{'pin':'b'*64},{'ident':'collector.primary'},{'token':0}]:self.assertEqual(self.admit(**kw),-1)
        self.assertNotIn('ADMIT',self.journal.read_text());self.assertEqual(self.admit(),0)
    def test_live_duplicate_cannot_evict_owner(self):
        self.open();self.admit();self.assertEqual(self.admit(token=200),-1);self.assertEqual(self.lib.sg_active(self.g,100),0)
    def test_clean_retirement_is_not_regrant(self):
        self.open();self.admit();self.assertEqual(self.lib.sg_release(self.g,100,1),0);self.assertEqual(self.admit(token=200),-1);self.assertEqual(self.lib.sg_release(self.g,100,1),-1)
    def test_invalid_retirement_cannot_release_live_owner(self):
        self.assertEqual(self.lib.sg_release(None,100,1),-1)
        self.open();self.assertEqual(self.admit(),0)
        for token in (0,200):
            self.assertEqual(self.lib.sg_release(self.g,token,1),-1)
            self.assertEqual(self.lib.sg_active(self.g,100),0)
        self.assertNotIn('CLEAN',self.journal.read_text())
    def test_unclean_disconnect_and_restart_remain_blocked(self):
        self.open();self.admit();self.lib.sg_release(self.g,100,0);self.close();self.open();self.assertEqual(self.admit(),-1);self.assertIn('ABORT',self.journal.read_text())
    def test_crash_residue_requires_new_exact_generation_operation(self):
        self.open();self.admit();self.close();self.open();self.assertEqual(self.admit(),-1);self.close()
        self.write(2,1,'approve2');self.assertTrue(self.open());self.assertEqual(self.admit(token=200),0);self.assertNotIn('CLEAN',self.journal.read_text())
        self.assertEqual(self.lib.sg_release(self.g,100,1),-1);self.assertEqual(self.lib.sg_active(self.g,200),0)
    def test_generation_cannot_skip_or_claim_absent_predecessor(self):
        self.write(2,1,'approve2');self.assertFalse(self.open())
        self.write();self.open();self.admit();self.close();self.write(3,2,'approve3');self.assertFalse(self.open())
    def test_recovery_cannot_reuse_operation_id(self):
        self.open();self.admit();self.close();self.write(2,1,'approve1');self.assertFalse(self.open())
    def test_same_client_id_cannot_be_reassigned_to_another_cn(self):
        self.open();self.admit();self.close();self.write(2,1,'approve2');self.policy.write_text(self.policy.read_text().replace('producer\t','collector\t'));self.assertFalse(self.open())
    def test_namespace_mismatch_refused(self):
        self.open();self.close();self.policy.write_text(self.policy.read_text().replace('deployment','other'));self.assertFalse(self.open())
    def test_torn_journal_refused(self):
        self.open();self.admit();self.close()
        with self.journal.open('a') as f:f.write('partial')
        self.assertFalse(self.open())
    def test_duplicate_admit_journal_refused(self):
        self.open();self.admit();self.close();lines=self.journal.read_text().splitlines(True)
        with self.journal.open('a') as f:f.write(lines[-1])
        self.assertFalse(self.open())
    def test_policy_and_journal_permissions_and_aliases(self):
        self.policy.chmod(0o644);self.assertFalse(self.open());self.policy.chmod(0o600)
        self.open();self.close();other=self.root/'other';self.journal.rename(other);self.journal.symlink_to(other);self.assertFalse(self.open());self.journal.unlink();os.link(other,self.journal);self.assertFalse(self.open())
    def test_exclusive_process_lock(self):
        self.assertTrue(self.open());second=self.lib.sg_open(os.fsencode(self.policy),os.fsencode(self.journal));self.assertFalse(second);self.assertEqual(self.admit(),0)
    def test_malformed_policy_and_duplicate_scope(self):
        self.write(extra=f'producer\tproducer.primary\t{PIN}\t1\t0\totherop\tnegative\n');self.assertFalse(self.open())
        self.write();self.policy.write_text(self.policy.read_text().replace('producer.primary','producer/#'));self.assertFalse(self.open())
    def test_expiry_and_clock_rollback_revoke_data_access(self):
        for stamp in (1700000600,1699999999):
            self.lib.set_now(1700000000);self.write();self.open();self.admit();self.lib.set_now(stamp);self.assertEqual(self.lib.sg_active(self.g,100),-1)
            ident=ctypes.create_string_buffer(128);self.assertEqual(self.lib.sg_expire(self.g,ident),1);self.assertEqual(ident.value,b'producer.primary');self.assertEqual(self.admit(token=200),-1)
            self.close();self.lib.set_now(1700000000);self.journal.unlink()
    def test_policy_maximum_one_day(self):
        self.write(expiry=1700086401);self.assertFalse(self.open());self.write(expiry=1699999999);self.assertFalse(self.open())
    def test_bounded_journal_failure_never_allows_new_admission(self):
        self.open()
        with self.journal.open('a') as f:f.write('X'*1048576)
        self.assertEqual(self.admit(),-1);self.assertEqual(self.admit(token=200),-1)
    def test_negative_connection_grant_never_gets_data_rights(self):
        self.write(extra=f'producer\tproducer.negative\t{PIN}\t1\t0\tapprove-negative\tnegative\n')
        self.open();self.assertEqual(self.admit(),0);self.assertEqual(self.admit(ident='producer.negative',token=200),0)
        self.assertEqual(self.lib.sg_active(self.g,200),-1);self.assertEqual(self.lib.sg_active(self.g,100),0)
        self.assertEqual(self.lib.sg_release(self.g,200,1),0);self.assertEqual(self.lib.sg_active(self.g,100),0)
    def test_concurrent_attempts_allow_exactly_one_owner(self):
        self.open();results=[];lock=threading.Lock();barrier=threading.Barrier(12)
        def worker(token):
            barrier.wait();result=self.admit(token=token)
            with lock:results.append(result)
        threads=[threading.Thread(target=worker,args=(100+i,)) for i in range(12)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertEqual(results.count(0),1);self.assertEqual(results.count(-1),11)
if __name__=='__main__':unittest.main()
