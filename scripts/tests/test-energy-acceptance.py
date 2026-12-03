from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location('lane',Path(__file__).resolve().parents[1]/'energy-acceptance.py');lane=importlib.util.module_from_spec(spec);spec.loader.exec_module(lane)

class AcceptanceBoundaryTests(unittest.TestCase):
    def fixture(self):
        rows=[{'caseId':f'AC{i:02d}','executionStatus':'EXECUTED_PASS_PENDING_REVIEW' if i==26 else 'BLOCKED_NOT_EXECUTED'} for i in range(1,44)]
        return {'kind':'CANDIDATE_SIMULATED_PROVIDER_INTEGRATION_EXECUTION_NOT_ADMISSION','sourceCommit':'0'*40,'sourceManifestSHA256':'0'*64,'caseBaselineUpdated':False,'cases':rows,'counts':{'EXECUTED_PASS_PENDING_REVIEW':1,'EXECUTED_FAIL':0,'BLOCKED_NOT_EXECUTED':42},'admissionVerified':False,'physicalCertification':False,'operatingControl':'DENY'}
    def test_candidate_pass_does_not_become_admission(self):
        out=lane.summarize(self.fixture());self.assertFalse(out['authenticAdmissionVerified']);self.assertEqual(out['passedPendingReviewCaseIds'],['AC26'])
    def test_coverage_counts_and_authority_cannot_be_forged(self):
        for mutate in [lambda d:d['cases'].pop(),lambda d:d['cases'].__setitem__(1,deepcopy(d['cases'][0])),lambda d:d['counts'].update(EXECUTED_PASS_PENDING_REVIEW=43),lambda d:d.update(admissionVerified=True),lambda d:d.update(caseBaselineUpdated=True),lambda d:d.update(sourceCommit='unknown'),lambda d:d.update(operatingControl='ALLOW'),lambda d:d['cases'][0].update(executionStatus='PASS')]:
            data=self.fixture();mutate(data)
            with self.assertRaises(ValueError):lane.summarize(data)


# Fixture helpers exercise coordinator process arguments and staging only;
# their synthetic counts are never published as Energy acceptance evidence.
class CoordinatorExecutionTests(unittest.TestCase):
    def exercise(self,transport_exit=0):
        import json,tempfile
        from unittest.mock import patch
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name);workspace=base/'workspace';ci=base/'CI';root=workspace/'RealityEngine_Machines/machine_factory/domains/energyInfrastructure';tools=root/'tools';tools.mkdir(parents=True);(ci/'scripts/lib').mkdir(parents=True);(ci/'config').mkdir()
        for name in ['transport-profile.json','transport-inventory.json','transport-bom.json','transport-bom-components.json']:(ci/'config'/name).write_text('{}')
        (ci/'scripts/lib/re_pki.py').write_text('# fixture\n');tls=workspace/'localAIStack/services/api/core/lane_tls.py';tls.parent.mkdir(parents=True);tls.write_text('# fixture\n')
        for name in ['check-transport-inventory.py','transport-bom.py']:(ci/'scripts'/name).write_text('print("fixture PASS")\n')
        for name in ['verify_package.py','report_completion.py']:(tools/name).write_text('print("{}")\n')
        (tools/'check_ei05_advisories.py').write_text('raise SystemExit(2)\n')
        (tools/'run_factor_provider_security.py').write_text(f'raise SystemExit({transport_exit})\n')
        fixture=AcceptanceBoundaryTests().fixture()
        (tools/'run_integrated_accounting.py').write_text('import json,sys\nfrom pathlib import Path\nout=Path(sys.argv[sys.argv.index("--work-dir")+1])\n(out/"execution.json").write_text('+repr(json.dumps(fixture))+')\n')
        (root/'assets').mkdir()
        for name in lane.LIFECYCLE_SOURCES:
            if not (tools/name).exists():(tools/name).write_text('# fixture\n')
        for name in lane.LIFECYCLE_PROFILES:(root/'assets'/name).write_text('{}')
        lifecycle_script='''import sys,json,hashlib
from pathlib import Path
out=Path(sys.argv[sys.argv.index('--output')+1]);out.mkdir()
root=Path(__file__).resolve().parents[1]
rows=[]
for name in SCENARIOS:
 p=out/name/'trace.json';p.parent.mkdir();p.write_text('[]')
 rows.append({'scenario':name,'checks':{'fixture':True},'result':'PASS','traceSHA256':hashlib.sha256(p.read_bytes()).hexdigest()})
record={'kind':'ACTUAL_TEST_ONLY_LIFECYCLE_CONTACT_RELAY_JOIN','result':'PASS','scenarios':rows,'domainAdmission':False,'physicalOperationPerformed':False,'fullAcceptanceCasesRun':0,'controlAction':'DENY','oracleReview':'PENDING_INDEPENDENT_REVIEW'}
record['sourceSHA256']={name:hashlib.sha256((root/'tools'/name).read_bytes()).hexdigest() for name in SOURCES}
record['profileSHA256']={name:hashlib.sha256((root/'assets'/name).read_bytes()).hexdigest() for name in PROFILES}
(out/'report.json').write_text(json.dumps(record))
'''.replace('SCENARIOS',repr(sorted(lane.LIFECYCLE_SCENARIOS))).replace('SOURCES',repr(lane.LIFECYCLE_SOURCES)).replace('PROFILES',repr(lane.LIFECYCLE_PROFILES))
        (tools/'run_lifecycle_contact_scenarios.py').write_text(lifecycle_script)
        original=lane.subprocess.check_output
        def checked(args,**kwargs):return '0'*40 if args[0]=='git' else original(args,**kwargs)
        with patch.object(lane,'CI',ci),patch.object(lane.subprocess,'check_output',checked):return lane.run(workspace,base/'run')
    def test_complete_stage_sequence_is_incomplete_not_admission(self):
        result=self.exercise();self.assertEqual(result['result'],'INCOMPLETE_REQUIRES_REMAINING_CASES_AND_INDEPENDENT_ADMISSION')
        self.assertEqual([s['stage'] for s in result['stages']],['package','completion','transport-inventory','transport-bom','advisory','lifecycle','factor-transport','accounting'])
        self.assertEqual(result['supportingLifecycle']['fullAcceptanceCasesRun'],0)
        self.assertEqual(result['candidateExecution']['passedPendingReviewCaseIds'],['AC26']);self.assertFalse(result['authenticAdmissionVerified'])
    def test_lifecycle_cannot_forge_cases_pins_counts_or_trace_bytes(self):
        import json
        self.exercise()
        base=Path(self.temp.name);root=base/'workspace/RealityEngine_Machines/machine_factory/domains/energyInfrastructure';evidence=base/'run/lifecycle'
        original=json.loads((evidence/'report.json').read_text())
        for mutate in [lambda d:d.update(domainAdmission=True),lambda d:d.update(fullAcceptanceCasesRun=8),lambda d:d['scenarios'].pop(),lambda d:d['scenarios'][0]['checks'].update(fixture='true'),lambda d:d['sourceSHA256'].update(microgrid_lifecycle='0'*64)]:
            record=deepcopy(original);mutate(record)
            with self.assertRaises(ValueError):lane.summarize_lifecycle(record,root,evidence)
        (evidence/original['scenarios'][0]['scenario']/'trace.json').write_text('["changed"]')
        with self.assertRaises(ValueError):lane.summarize_lifecycle(original,root,evidence)

    def test_transport_failure_stops_accounting_without_a_false_pass(self):
        result=self.exercise(1);self.assertEqual(result['result'],'FAIL');self.assertIsNone(result['candidateExecution'])

if __name__=='__main__':unittest.main()
