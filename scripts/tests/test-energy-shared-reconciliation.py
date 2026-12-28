"""Receiver safety around shared-native capability, scopes and partial failure."""
import copy
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/lib'))
from energy_mqtt_receiver import DurableReceiver
spec=importlib.util.spec_from_file_location('receiver_test_helpers',ROOT/'scripts/tests/test-mqtt-receiver-reconciliation.py')
helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)

class NativePE(helpers.PE):
    def __init__(self):
        super().__init__();self.calls=[];self.supported=True;self.lose_reply=False
    def __call__(self,method,path,body=None):
        self.calls.append((method,path))
        if method=='PATCH' and 'reconcileExpired' in body:
            ident=path.rsplit('/',1)[1]
            if not self.supported:return {'source':copy.deepcopy(self.rows[ident])}
            self.rows[ident]['active']=False
            if self.lose_reply:raise ConnectionError('Lost scoped reply')
            return {'source':copy.deepcopy(self.rows[ident]),'reconciliation':{
                'version':1,'scope':'SOURCE_REGION','cacheFence':True,'sensorWritesReplayed':0}}
        if method=='GET' and path=='/api/state':
            return {'sources':copy.deepcopy(list(self.rows.values())), 'assembledVector':[0]*64}
        result=super().__call__(method,path,body)
        if method=='POST' and path=='/api/sources':
            self.rows[body['id']].update(lastUpdated=None,lastValue=[])
            result={'source':copy.deepcopy(self.rows[body['id']])}
        return result

class Shared(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.manifest,cls.projector,cls.validator=helpers.load_machines(MACHINES)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'receiver';self.pe=NativePE()
        self.receiver=self.open(True);self.addCleanup(lambda:self.receiver.close())
        self.receiver.provision()
        self.pe.rows['foreign']={'id':'foreign','sensorId':'foreign','name':'foreign','type':'sensor','origin':'mqtt',
            'ttlMs':10000,'region':{'offset':55,'length':1},'active':True,'lastUpdated':16000,'lastValue':[.75]}
    def open(self,create=False,policy='native-shared-source-retirement'):
        return DurableReceiver(self.path,self.manifest,self.validator,self.pe,owner='owner',session='s1',
            collector_epoch='epoch1',expected_peer_sha256='a'*64,create=create,reconciliation_policy=policy)
    def reconcile(self,**kwargs):
        return self.receiver.reconcile_shared(producer_quiesced=True,now_ms=lambda:16001,clock_uncertainty_ms=0,**kwargs)
    def test_scoped_receipt_preserves_foreign_and_never_resets(self):
        before=copy.deepcopy(self.pe.rows['foreign']);receipt=self.reconcile()
        self.assertEqual(self.pe.rows['foreign'],before)
        self.assertTrue(receipt['sharedPEScopedRetirement'])
        self.assertFalse(receipt['ownedPECompositionReset'])
        self.assertFalse(receipt['globalResetIssued'])
        self.assertFalse(receipt['rePushIssued'])
        self.assertEqual(self.pe.writes,0)
        self.assertNotIn(('POST','/api/reset'),self.pe.calls)
        self.assertNotIn(('POST','/api/push'),self.pe.calls)
    def test_shared_binding_cannot_downgrade_or_globally_reset(self):
        with self.assertRaises(ValueError):self.receiver.reconcile()
        with self.assertRaises(ValueError):self.receiver.reconcile_native(producer_quiesced=True,
            exclusive_pe=True,now_ms=lambda:16001,clock_uncertainty_ms=0)
        self.receiver.close()
        for policy in ('fixture-invalidation','native-ttl-drain'):
            with self.assertRaises(ValueError):self.open(policy=policy)
        self.receiver=self.open();self.assertFalse(self.receiver.ready)
    def test_unsupported_native_capability_stays_hold(self):
        self.pe.supported=False
        with self.assertRaisesRegex(ValueError,'unsupported'):self.reconcile()
        self.assertFalse(self.receiver.ready)
        self.assertEqual(self.receiver.inspect()['phase'],'HOLD')
    def test_overlap_or_alias_refused_before_mutation(self):
        owned=next(i for i in self.pe.rows if i!='foreign')
        for change in ({'region':self.pe.rows[owned]['region']},{'sensorId':owned}):
            original=copy.deepcopy(self.pe.rows['foreign']);self.pe.rows['foreign'].update(change)
            before=copy.deepcopy(self.pe.rows)
            with self.assertRaises(ValueError):self.reconcile()
            self.assertEqual(self.pe.rows,before);self.pe.rows['foreign']=original
    def test_missing_or_replaced_source_stays_hold(self):
        ident=next(i for i in self.pe.rows if i!='foreign');self.pe.rows[ident]['name']='replacement'
        with self.assertRaises(ValueError):self.reconcile()
        del self.pe.rows[ident]
        with self.assertRaises(ValueError):self.reconcile()
        self.assertNotIn(ident,self.pe.rows)
    def test_lost_partial_retirement_never_replays_sensor_write(self):
        self.pe.lose_reply=True
        with self.assertRaises(ConnectionError):self.reconcile()
        self.assertEqual(self.receiver.inspect()['phase'],'HOLD')
        self.receiver.close();self.receiver=self.open();self.pe.lose_reply=False
        receipt=self.reconcile()
        self.assertEqual(receipt['sensorWritesReplayed'],0);self.assertEqual(self.pe.writes,0)
    def test_success_ack_with_stale_cached_cells_cannot_grant_ready(self):
        original=NativePE.__call__
        from unittest.mock import patch
        def stale(pe,method,path,body=None):
            result=original(pe,method,path,body)
            if method=='GET' and path=='/api/state':result['assembledVector'][0]=.5
            return result
        with patch.object(NativePE,'__call__',stale):
            with self.assertRaisesRegex(ValueError,'readback not zero'):self.reconcile()
        self.assertFalse(self.receiver.ready)
        self.assertEqual(self.receiver.inspect()['phase'],'HOLD')

    def test_restart_between_source_and_state_reads_stays_hold(self):
        original=NativePE.__call__
        from unittest.mock import patch
        def restart(pe,method,path,body=None):
            if method=='GET' and path=='/api/state':pe.rows.clear()
            return original(pe,method,path,body)
        with patch.object(NativePE,'__call__',restart):
            with self.assertRaisesRegex(ValueError,'missing or replaced'):self.reconcile()
        self.assertFalse(self.receiver.ready)
        self.assertEqual(self.receiver.inspect()['phase'],'HOLD')
        self.assertEqual(self.receiver.inspect()['reconciliations'],[])

    def test_state_snapshot_rechecks_inactivity_lease_conflict_and_inventory(self):
        original=NativePE.__call__
        from unittest.mock import patch
        for fault in ('active','lease','conflict','duplicate','missing'):
            def changed(pe,method,path,body=None):
                result=original(pe,method,path,body)
                if method=='GET' and path=='/api/state':
                    row=next(r for r in result['sources'] if r['id']!='foreign')
                    if fault=='active':row['active']=True
                    if fault=='lease':row.update(lastUpdated=16000,lastValue=[.5])
                    if fault=='conflict':result['sources'][-1]['region']=row['region']
                    if fault=='duplicate':result['sources'].append(copy.deepcopy(row))
                    if fault=='missing':del result['sources']
                return result
            with self.subTest(fault=fault),patch.object(NativePE,'__call__',changed):
                with self.assertRaises(ValueError):self.reconcile()
                self.assertFalse(self.receiver.ready)
                self.assertEqual(self.receiver.inspect()['phase'],'HOLD')
                self.assertEqual(self.receiver.inspect()['reconciliations'],[])

    def test_empty_foreign_interval_does_not_block_receiver(self):
        self.pe.rows['foreign']['region']={'offset':0,'length':0}
        receipt=self.reconcile()
        self.assertTrue(self.receiver.ready)
        self.assertTrue(receipt['scopedReadback']['sameSnapshotSourcesAndCells'])

    def test_live_sample_refuses_native_retirement(self):
        ident=next(i for i in self.pe.rows if i!='foreign')
        self.pe.rows[ident].update(lastUpdated=16000,lastValue=[.5],active=True)
        before=copy.deepcopy(self.pe.rows)
        with self.assertRaisesRegex(ValueError,'expired'):self.reconcile()
        self.assertEqual(self.pe.rows,before)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--machines',required=True)
    args,rest=parser.parse_known_args();MACHINES=args.machines
    unittest.main(argv=[sys.argv[0],*rest])
