"""Physical bench for the two boards: original F407 image, WB55 CPU2 and SFSA protection."""
import pathlib

from plaimera.adapters.bench import PhysicalRig
from plaimera.domain.models import AcquisitionError,sha256_file


class BleRig(PhysicalRig):
 def application_image(self,dut,code,variant):
  if dut.platform!='F407_BNRG':return super().application_image(dut,code,variant)
  original=self.config['devices'][dut.platform].get('original_images',{}).get(variant,{})
  if original.get('source_commit')!='fb85ebc09b9132c9a18a8483651713a9b69d81ea':raise AcquisitionError('original source image provenance missing')
  if not original.get('path'):raise AcquisitionError('original baseline image path is not configured')
  path=pathlib.Path(original['path'])
  if not path.is_file() or sha256_file(path)!=original.get('sha256'):raise AcquisitionError('original baseline image missing or digest changed')
  return {'path':str(path.resolve()),'bytes':path.stat().st_size,'sha256':original['sha256'],'source_commit':original['source_commit']}

 def check_before_flash(self,dut,cfg,observed,image):
  if dut.platform!='WB55':return
  expected=cfg.get('cpu2',{})
  if hasattr(self,'expected_manifest'):
   pinned=self.expected_manifest.entry('cpu2:stack')
   if expected.get('binary_sha256')!=pinned['sha256'] or expected.get('install_address')!=pinned['install_address']:raise AcquisitionError('bench CPU2 configuration differs from the frozen manifest before flash')
  for k in ['version','binary_sha256']:
   if not expected.get(k) or observed.get('cpu2',{}).get(k)!=expected[k]:raise AcquisitionError('installed CPU2 identity mismatch: '+k)
  raw=observed.get('sfsa')
  if raw is None:raise AcquisitionError('live SFSA was not measured before flashing')
  sfsa=int(str(raw),0) if isinstance(raw,str) else int(raw)
  if not 1<=sfsa<=255:raise AcquisitionError('invalid SFSA')
  end=0x08000000+int(image['bytes'])
  if end>min(0x08000000+(sfsa<<12),int(expected['install_address'],0)):raise AcquisitionError('CPU1 image overlaps live protected/CPU2 flash')

 def installed_configuration_matches(self,dut,manifest,code):
  if not super().installed_configuration_matches(dut,manifest,code):return False
  if dut.platform=='WB55':
   expected=manifest.entry('cpu2:stack');actual=dut.image['identity']['cpu2']
   return actual['binary_sha256']==expected['sha256'] and actual['version'].lower().lstrip('v')==expected['version'].lower().lstrip('v')
  return True
