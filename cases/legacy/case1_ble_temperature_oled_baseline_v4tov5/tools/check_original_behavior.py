#!/usr/bin/env python3
"""Compare actual unchanged source against both portable bindings at the sensor seam."""
import json,os,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[4]
SOURCE = ROOT / "cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/source"

def main():
 out=ROOT/'runs/original-comparison';out.mkdir(parents=True,exist_ok=True);rows=[]
 env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'}
 subprocess.run(['make','-s','-C',str(SOURCE/'host'),f'REFERENCE={ROOT / "cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/reference"}','all'],check=True,env=env)
 for sc in ['stream','refusal','advretry','fault','rapid','wrap','uptime','startup']:
  traces={}
  for b in ['original','bnrg','wb']:
   trace=out/f'{sc}-{b}.trace.jsonl';cmd=out/f'{sc}-{b}.cmd.jsonl'
   r=subprocess.run([str(SOURCE/f'host/build/harness_{b}_fixture'),'--scenario',sc,'--trace',str(trace),'--cmdlog',str(cmd)],capture_output=True,text=True,env=env)
   (out/f'{sc}-{b}.log').write_text(r.stdout+r.stderr)
   if r.returncode:raise SystemExit(f'{b}/{sc}: {r.stdout+r.stderr}')
   events=[json.loads(x) for x in trace.read_text().splitlines()]
   traces[b]=[(x.get('session'),x.get('event'),x.get('char'),'<board-name>' if x.get('event')=='adv' else x.get('value')) for x in events if x.get('event')!='result']
  row={'scenario':sc,'bnrg_equal_original':traces['bnrg']==traces['original'],'wb_equal_original':traces['wb']==traces['original']};rows.append(row)
  if not all(row[x] for x in ['bnrg_equal_original','wb_equal_original']):
   for b in ['bnrg','wb']:
    if traces[b]!=traces['original']:
     import difflib
     (out/f'{sc}-{b}.diff').write_text('\n'.join(difflib.unified_diff([str(x) for x in traces['original']],[str(x) for x in traces[b]])))
 (out/'result.json').write_text(json.dumps({'original_commit':'fb85ebc09b9132c9a18a8483651713a9b69d81ea','origin':'host_model','normalization':'timestamps ignored; declared board-name delta only','rows':rows},indent=2)+'\n')
 print(json.dumps(rows,indent=1))
 if not all(x['bnrg_equal_original'] and x['wb_equal_original'] for x in rows):raise SystemExit(1)
if __name__=='__main__':main()
