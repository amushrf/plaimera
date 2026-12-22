"""Regressions for audit defects and physical execution ordering. Synthetic rigs only."""
import hashlib,json,pathlib,subprocess,sys,tempfile,types,unittest
from plaimera.stages.prepare.pins import verify_repo
from plaimera.adapters.llm import FrozenModel
from plaimera.domain.models import Blocked,AcquisitionError
from tests import ble_checks
PhysicalRig=ble_checks("rig").BleRig

class PinsTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.f=self.root/'a.h';self.f.write_text('original')
  def git(*args):return subprocess.run(['git','-C',str(self.root),*args],capture_output=True,check=True)
  self.git=git;git('init');git('add','a.h');git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-m','base')
 def tearDown(self):self.tmp.cleanup()
 def test_modified_staged_untracked_and_deleted_dependencies(self):
  self.assertEqual(verify_repo(self.root,{}),[])
  self.f.write_text('dirty');self.assertTrue(any('modified' in x for x in verify_repo(self.root,{})))
  self.git('add','a.h');self.assertTrue(any('staged' in x for x in verify_repo(self.root,{})))
  self.git('reset','--hard','HEAD');(self.root/'extra.h').write_text('injected');self.assertTrue(any('untracked' in x for x in verify_repo(self.root,{})))
  (self.root/'extra.h').unlink();self.f.unlink();self.assertTrue(any('deleted' in x for x in verify_repo(self.root,{})))

class StubFrozen(FrozenModel):
 def request(self,path,body=None):
  if path=='/props':return {'model_path':self.config['weights_path'],'default_generation_settings':{'n_ctx':2048},'build_info':'unit-test-runtime'}
  if path=='/tokenize':return {'tokens':list(range(len(body['content'])))}
  if path=='/completion':
   self.sent=body
   return {'content':json.dumps({'edits':[],'rationale':'test','citations':['task:contract']}),'tokens_evaluated':len(body['prompt']),'tokens_predicted':7,'stop_type':getattr(self,'stop_type','eos'),'truncated':False}
  raise AssertionError(path)
class FrozenModelTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();p=pathlib.Path(self.tmp.name);self.weights=p/'weights';self.weights.write_bytes(b'test weights')
  config={'backend':'llama_cpp','endpoint':'http://127.0.0.1:1','weights_path':str(self.weights),'weights_sha256':hashlib.sha256(self.weights.read_bytes()).hexdigest(),'context_tokens':1000,'output_tokens':200,'wrapper':'chatml','runtime_version':'unit-test'}
  self.cfg=p/'config.json';self.cfg.write_text(json.dumps(config));self.model=StubFrozen(self.cfg)
  self.task=types.SimpleNamespace(step=types.SimpleNamespace(permitted_files=('a.c',),id='MAP:X'),attempt=1)
 def tearDown(self):self.tmp.cleanup()
 def test_full_serialized_prompt_and_reserved_output(self):
  self.assertGreater(self.model.prompt_tokens('prompt'),len('prompt'));self.assertFalse(self.model.fits('x'*850))
  with self.assertRaises(Blocked):self.model.generate_patch('x'*850,self.task)
 def test_truncated_output_is_never_applied(self):
  self.model.stop_type='limit'
  with self.assertRaises(Blocked):self.model.generate_patch('prompt',self.task)
  self.assertEqual(self.model.usage['output_tokens'],7)
 def test_weight_change_blocks(self):
  self.weights.write_bytes(b'changed')
  with self.assertRaises(Blocked):self.model.check_identity()
 def test_server_receives_exact_counted_tokens(self):
  patch=self.model.generate_patch('prompt',self.task);self.assertEqual(patch.citations,('task:contract',));self.assertEqual(len(self.model.sent['prompt']),self.model.prompt_tokens('prompt'))

class PhysicalOrderingTest(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_capture_ready_before_scenario_reset(self):
  marker=self.root/'reset';cmd=[sys.executable,'-u','-c',"import pathlib,time; pathlib.Path(r'{cmdlog}').write_text(''); print('CAPTURE_READY',flush=True); time.sleep(20)"]
  reset=[sys.executable,'-c',f"import pathlib; pathlib.Path({str(marker)!r}).write_text('reset')"]
  rig=PhysicalRig({'devices':{'WB55':{'serial':'test','capture':cmd,'capture_ready':'CAPTURE_READY','reset':reset}}});dut=rig.device_for('WB55')
  with rig.capture_all(dut,self.root,'episode'):
   self.assertTrue(marker.exists());self.assertTrue(pathlib.Path(rig.active['cmdlog']).exists())
 def test_unsafe_live_sfsa_prevents_flash(self):
  image=self.root/'cpu1.bin';image.write_bytes(b'cpu1 image');marker=self.root/'flashed'
  class TC:
   def build_board(_,code,variants):return types.SimpleNamespace(ok=True,artifacts={'fixture.bin':{'path':str(image),'bytes':image.stat().st_size,'sha256':hashlib.sha256(image.read_bytes()).hexdigest()}})
  identity={'serial':'test','sfsa':0,'cpu2':{'version':'V1.24.0','binary_sha256':'0'*64}}
  cfg={'devices':{'WB55':{'serial':'test','cpu2':{**identity['cpu2'],'install_address':'0x080D0000'},'identity':[sys.executable,'-c',f'print({json.dumps(identity)!r})'],'flash':[sys.executable,'-c',f'open({str(marker)!r},"w").close()']}}}
  rig=PhysicalRig(cfg,TC());dut=rig.device_for('WB55');snap=types.SimpleNamespace(root=self.root,revision='r')
  with self.assertRaises(AcquisitionError):rig.flash_application(dut,snap)
  self.assertFalse(marker.exists())

class PhysicalFixtureTest(unittest.TestCase):
 def setUp(self):
  BehaviorComparator=ble_checks("behavior").BleBehavior
  self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name)
  self.cmp=BehaviorComparator({'service_uuid':'svc','characteristics':{'TEMP':{'uuid':'temp'}},'physical_fixture':{'payloads':['c409','f3fd','350c'],'cadence_ms':[700,1500],'minimum_per_subscription':2,'compare_notifications_per_window':2}})
 def tearDown(self):self.tmp.cleanup()
 def episode(self,values):
  from plaimera.domain.models import Episode,CheckStatus
  rows=[{'event':'subscribe','session':1,'t':0,'char':'TEMP','value':'0100'}]+[{'event':'notify','session':1,'t':1000*(i+1),'char':'TEMP','value':x} for i,x in enumerate(values)]+[{'event':'disconnect','session':1,'t':1000*(len(values)+1),'char':'','value':''}]
  path=self.root/(values[0]+str(len(values))+'.jsonl');path.write_text('\n'.join(json.dumps(r) for r in rows))
  return Episode('e','r','stream',1,'synthetic','hil',CheckStatus.PASS,path,None,{'failures':0})
 def test_declared_phase_and_count_variation_after_validation(self):
  from plaimera.stages.migrate.verify.a10_behavior import Baseline
  from plaimera.domain.models import CheckStatus
  source=self.episode(['c409','f3fd','350c']);target=self.episode(['f3fd','350c'])
  baseline=Baseline('l',{'stream':self.cmp.canonicalize_peer_events(source)},[source],{},'hil')
  status,diffs=self.cmp.compare_behavior(baseline,[target],{'suite':[{'scenario':'stream','trials':1}],'scenarios':['stream'],'expected_deltas':[]})
  self.assertEqual(status,CheckStatus.PASS,diffs)
 def test_duplicate_is_rejected_even_when_canonical_values_match(self):
  from plaimera.stages.migrate.verify.a10_behavior import Baseline
  from plaimera.domain.models import CheckStatus
  source=self.episode(['c409','f3fd']);target=self.episode(['f3fd','f3fd'])
  baseline=Baseline('l',{'stream':self.cmp.canonicalize_peer_events(source)},[source],{},'hil')
  status,diffs=self.cmp.compare_behavior(baseline,[target],{'suite':[{'scenario':'stream','trials':1}],'scenarios':['stream'],'expected_deltas':[]})
  self.assertEqual(status,CheckStatus.FAIL);self.assertTrue(any(x['change']=='physical_fixture_violation' for x in diffs))

class ArchiveIdentityTest(unittest.TestCase):
 def test_repeated_labels_preserve_previous_archive(self):
  from plaimera.artifacts import EvidenceArchive
  with tempfile.TemporaryDirectory() as tmp:
   case=types.SimpleNamespace(id='case',manifest=types.SimpleNamespace(hash='h',entries=(),paths={}),protocol={},model=None,rig=None)
   archive=EvidenceArchive(pathlib.Path(tmp));first=archive.start(case,'same-label');(first/'sentinel').write_text('preserve');second=archive.start(case,'same-label')
   self.assertNotEqual(first,second);self.assertEqual((first/'sentinel').read_text(),'preserve')

if __name__=='__main__':unittest.main()
