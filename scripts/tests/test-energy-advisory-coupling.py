import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from energy_advisory_coupling import authorize,digest

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.evidence={'nativeObservation':{'sequence':3},'allowedAssets':{'battery':{'minimumKw':'1','maximumKw':'2'}}}
        self.accepted={'status':'ADVISORY_REQUIRES_INDEPENDENT_VALIDATION','actuationAuthorized':False,'completionVerified':False,
            'task':{'role':'dispatch-planner','principal':'energy-dispatch-planner','operation':'propose-storage-dispatch','evidenceSHA256':digest(self.evidence),'expiresAtMs':2000},
            'result':{'assetId':'battery','operation':'dispatch_kw','value':'1.5','unit':'kW'}}
    def test_exact_scoped_proposal(self):
        self.assertEqual(authorize(self.accepted,self.evidence,now_ms=1000)['value'],'1.5')
    def test_authority_identity_and_evidence_refusals(self):
        for key,value in [('actuationAuthorized',True),('completionVerified',True),('status','APPROVED')]:
            a=copy.deepcopy(self.accepted);a[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):authorize(a,self.evidence,now_ms=1000)
        for key,value in [('principal','foreign'),('role','assurance-analyst'),('operation','approve'),('evidenceSHA256','a'*64),('expiresAtMs',1000)]:
            a=copy.deepcopy(self.accepted);a['task'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):authorize(a,self.evidence,now_ms=1000)
    def test_asset_operation_unit_and_envelope_refusals(self):
        for key,value in [('assetId','breaker'),('operation','set_closed'),('unit','W'),('value','0'),('value','2.01'),('value','NaN'),('value',1.5)]:
            a=copy.deepcopy(self.accepted);a['result'][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):authorize(a,self.evidence,now_ms=1000)
    def test_model_cannot_supply_grant_or_signature(self):
        a=copy.deepcopy(self.accepted);a['result']['signature']='model-authority'
        with self.assertRaises(ValueError):authorize(a,self.evidence,now_ms=1000)
if __name__=='__main__':unittest.main()
