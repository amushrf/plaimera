"""Physical bench adapter: explicit devices, bounded argv commands and retained captures."""
import contextlib,hashlib,json,pathlib,subprocess,time
from ...domain.models import AcquisitionError,CheckStatus,Device,sha256_file

class PhysicalRig:
 origin='hil'
 def __init__(self,config=None,toolchain=None):self.config=config or {};self.toolchain=toolchain;self.active={};self.snapshot=None
 def describe(self):return {'rig':'physical','origin':self.origin,'configured':bool(self.config),'config_sha256':hashlib.sha256(json.dumps(self.config,sort_keys=True).encode()).hexdigest()}
 def device_for(self,platform):
  cfg=self.config.get('devices',{}).get(platform)
  if not cfg or not cfg.get('serial'):raise AcquisitionError('explicit board serial is not configured for '+platform)
  return Device(str(cfg['serial']),platform,cfg.get('binding',platform))
 def bind_manifest(self,manifest):self.expected_manifest=manifest
 def supports(self,suite):return bool(suite) and all(x['scenario'] in self.config.get('scenarios',{}) for x in suite)
 def values(self,dut,**extra):return {'serial':dut.name,'peer_address':self.config['devices'][dut.platform].get('peer_address'),**dut.image,**self.active,**extra}
 def argv(self,template,values):
  if not isinstance(template,list) or not template:raise AcquisitionError('bench command must be a nonempty argument list')
  try:return [str(x).format_map(values) for x in template]
  except KeyError as e:raise AcquisitionError('bench command placeholder missing: '+str(e))
 def run(self,template,values,timeout=120):
  argv=self.argv(template,values)
  try:p=subprocess.run(argv,capture_output=True,text=True,timeout=timeout)
  except (OSError,subprocess.TimeoutExpired) as e:raise AcquisitionError(str(e))
  if p.returncode:raise AcquisitionError('bench command failed: '+str(argv[0])+': '+(p.stdout+p.stderr)[-400:])
  return p.stdout
 def flash_application(self,dut,code):
  if self.toolchain is None:raise AcquisitionError('physical rig lacks a toolchain adapter')
  variant=self.config.get('variant','fixture')
  image=self.application_image(dut,code,variant)
  image['image']=image['path'];dut.image=image;self.snapshot=code
  cfg=self.config['devices'][dut.platform];values=self.values(dut)
  # Identity and protection boundaries are checked before any write.
  try:observed=json.loads(self.run(cfg.get('identity'),values))
  except json.JSONDecodeError as e:raise AcquisitionError('board identity command did not return JSON: '+str(e))
  if observed.get('serial')!=dut.name:raise AcquisitionError('identity returned another device')
  self.check_before_flash(dut,cfg,observed,image)
  self.run(cfg.get('flash'),values,180)
  readback=pathlib.Path(code.root).parent/'physical-readback.bin';values['readback']=str(readback)
  self.run(cfg.get('readback'),values,180)
  if not readback.is_file() or sha256_file(readback)!=image['sha256']:raise AcquisitionError('application readback digest differs from built image')
  dut.revision=code.revision;dut.image['identity']=observed;dut.image['readback_sha256']=sha256_file(readback)
 def application_image(self,dut,code,variant):
  """The image to flash. A case overrides this when a platform uses a prebuilt baseline."""
  result=self.toolchain.build_board(code,[variant])
  if not result.ok:raise AcquisitionError('application image did not build: '+result.log[-400:])
  return dict(result.artifacts[variant+'.bin'])
 def check_before_flash(self,dut,cfg,observed,image):
  """Board-specific protection checks. Raise AcquisitionError to stop before any write."""
 def installed_configuration_matches(self,dut,manifest,code):
  if dut.revision!=code.revision:return False
  return True
 def restore_preconditions(self,dut,scenario):self.scenario=scenario
 @contextlib.contextmanager
 def capture_all(self,dut,out_dir,name):
  out_dir=pathlib.Path(out_dir);out_dir.mkdir(parents=True,exist_ok=True)
  self.active={'trace':str(out_dir/(name+'.trace.jsonl')),'cmdlog':str(out_dir/(name+'.cmd.jsonl')),'peerlog':str(out_dir/(name+'.peer.jsonl'))}
  cfg=self.config['devices'][dut.platform];ready=out_dir/(name+'.capture.log');process=None;stream=None
  try:
   capture=cfg.get('capture');pattern=cfg.get('capture_ready')
   if not capture or not pattern:raise AcquisitionError('stack capture command and readiness marker must be configured')
   stream=ready.open('w');process=subprocess.Popen(self.argv(capture,self.values(dut)),stdout=stream,stderr=subprocess.STDOUT)
   start=time.monotonic()
   while True:
    if pattern in ready.read_text(errors='replace'):break
    if process.poll() is not None:raise AcquisitionError('stack capture ended before READY')
    if time.monotonic()-start>10:raise AcquisitionError('stack capture did not become READY within 10 seconds')
    time.sleep(.05)
   # Capture is observably ready before the scenario reset.
   self.run(cfg.get('reset'),self.values(dut),30)
   yield self.active
  finally:
   if process is not None and process.poll() is None:
    process.terminate()
    try:process.wait(timeout=5)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
   if stream:stream.close()
 def run_peer_script(self,dut,scenario,out_dir,name,timeout=300):
  sc=self.config['scenarios'][scenario['scenario']];args=self.argv(sc['command'],self.values(dut))
  try:p=subprocess.run(args,capture_output=True,text=True,timeout=int(sc.get('timeout_s',timeout)))
  except (OSError,subprocess.TimeoutExpired) as e:raise AcquisitionError('peer acquisition failed: '+str(e))
  pathlib.Path(out_dir,name+'.peer.log').write_text(p.stdout+p.stderr)
  peer=pathlib.Path(self.active['peerlog']);cmdlog=pathlib.Path(self.active['cmdlog'])
  if p.returncode not in (0,1) or not peer.is_file() or not cmdlog.is_file():raise AcquisitionError('peer/capture acquisition incomplete; partial logs retained')
  events=[]
  try:events=[json.loads(x) for x in peer.read_text().splitlines() if x.strip()]
  except json.JSONDecodeError as e:raise AcquisitionError('invalid peer trace: '+str(e))
  result=next((x for x in reversed(events) if x.get('event')=='result'),None)
  if result is None:raise AcquisitionError('physical peer produced no final result')
  pathlib.Path(self.active['trace']).write_text(peer.read_text())
  return {'status':CheckStatus.PASS if p.returncode==0 and not result.get('failures') else CheckStatus.FAIL,'result':result,'trace':pathlib.Path(self.active['trace']),'cmdlog':cmdlog,'log':p.stdout+p.stderr}
