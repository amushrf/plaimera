#!/usr/bin/env python3
"""Read live SFSA; validate recorded CPU2 FUS evidence for the selected ST-LINK."""
import argparse,hashlib,json,pathlib,re,subprocess
def main():
 p=argparse.ArgumentParser();p.add_argument('--serial',required=True);p.add_argument('--cubeprog',default='STM32_Programmer_CLI');p.add_argument('--cpu2-record');a=p.parse_args()
 r=subprocess.run([a.cubeprog,'-c','port=SWD','sn='+a.serial,'-ob','displ'],capture_output=True,text=True,timeout=30)
 if r.returncode:raise SystemExit(r.stdout+r.stderr)
 text=r.stdout+r.stderr
 if a.serial not in text:raise SystemExit('programmer output does not identify requested serial')
 out={'serial':a.serial,'programmer_log_sha256':hashlib.sha256(text.encode()).hexdigest()}
 if a.cpu2_record:
  record=pathlib.Path(a.cpu2_record).resolve();d=json.loads(record.read_text())
  if d.get('serial')!=a.serial or not d.get('measured_at'):raise SystemExit('CPU2 record lacks matching serial/measurement time')
  for name in ['fus_log','provisioning_log']:
   log=(record.parent/d[name]['path']).resolve()
   if hashlib.sha256(log.read_bytes()).hexdigest()!=d[name]['sha256']:raise SystemExit('CPU2 provenance log digest changed')
  if d['version'].lower().lstrip('v') not in (record.parent/d['fus_log']['path']).read_text().lower():raise SystemExit('FUS log does not contain recorded stack version')
  if not re.fullmatch('[0-9a-f]{64}',d['binary_sha256']):raise SystemExit('invalid provisioned binary SHA-256')
  sfsa=re.search(r'\bSFSA\s*[:=]\s*(0x[0-9a-fA-F]+|\d+)',text)
  if not sfsa:raise SystemExit('live SFSA not present in programmer output')
  out.update(sfsa=int(sfsa.group(1),0),cpu2={'version':d['version'],'binary_sha256':d['binary_sha256'],'evidence':'recorded FUS/provisioning logs; not protected-flash readback'})
 print(json.dumps(out))
if __name__=='__main__':main()
