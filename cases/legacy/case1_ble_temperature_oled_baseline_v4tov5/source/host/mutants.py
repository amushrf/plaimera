#!/usr/bin/env python3
"""Compiling semantic negative controls. Build failures never count as kills."""
import json,pathlib,shutil,subprocess,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
MUTANTS=[
 ('byte_order','common/temperature_contract.c','out[0]=(uint8_t)bits;out[1]=(uint8_t)(bits>>8);','out[1]=(uint8_t)bits;out[0]=(uint8_t)(bits>>8);','test_core'),
 ('half_period','common/temperature_contract.h','#define TEMP_SAMPLE_PERIOD_MS 1000u','#define TEMP_SAMPLE_PERIOD_MS 500u','test_core'),
 ('finite_fixture','common/temperature_app.c','if((uint32_t)(now_ms-s.last_ms)>=TEMP_SAMPLE_PERIOD_MS)','if(s.stats.samples<3u && (uint32_t)(now_ms-s.last_ms)>=TEMP_SAMPLE_PERIOD_MS)','test_core'),
 ('subscription_gates_sensor','common/temperature_app.c','void temperature_step(uint32_t now_ms){','void temperature_step(uint32_t now_ms){if(!tsvc_subscribed(TSVC_TEMP))return;','test_core'),
 ('sensor_error_is_zero','common/temperature_app.c','else if(!board_temp_read(&centi)){++s.stats.sensor_errors;return false;}','else if(!board_temp_read(&centi)){++s.stats.sensor_errors;centi=0;}','test_core'),
 ('old_session_value','common/tsvc.c','++s.generation;s.pending=false;','++s.generation;s.pending_generation=s.generation;','test_core'),
 ('aci_in_timer_isr','wb55_cubewb/App/custom_app.c','UTIL_SEQ_SetTask(1u << CFG_TASK_TEMPERATURE_TICK_ID, CFG_SCH_PRIO_0);','temperature_step(tick_ms);','harness_wb_fixture'),
 ('no_advertisement_restart','f407_bluenrgms/Core/Src/port_bluenrgms.c','adv_pending = true;   /* the peripheral advertises; the central reconnects */','adv_pending = false;   /* restart lost */','harness_bnrg_fixture'),
 ('legacy_cccd_layout','wb55_cubewb/App/custom_stm.c','  aci_gatt_attribute_modified_event_rp0 *m =\n      (aci_gatt_attribute_modified_event_rp0 *)blecore_evt->data;','  typedef struct __attribute__((packed)) {uint16_t Connection_Handle,Attr_Handle;uint8_t Attr_Data_Length;uint16_t Offset;uint8_t Attr_Data[1];} old_t;\n  old_t *m=(old_t *)blecore_evt->data;','harness_wb_fixture')]
def main():
 rows=[]
 for name,file,old,new,program in MUTANTS:
  with tempfile.TemporaryDirectory() as tmp:
   fw=pathlib.Path(tmp)/'firmware';shutil.copytree(ROOT,fw,ignore=shutil.ignore_patterns('build','__pycache__'))
   p=fw/file;text=p.read_text()
   if text.count(old)!=1:raise SystemExit(name+': mutation anchor is not unique')
   p.write_text(text.replace(old,new,1));host=fw/'host'
   build=subprocess.run(['make','-s','SAN=','build/'+program],cwd=host,capture_output=True,text=True)
   if build.returncode:row={'mutant':name,'status':'INVALID_BUILD','log':build.stderr[-500:]}
   else:
    args=[str(host/'build'/program)]
    if program!='test_core':args+=['--scenario','stream','--trace',str(host/'trace.jsonl'),'--cmdlog',str(host/'cmd.jsonl')]
    r=subprocess.run(args,cwd=host,capture_output=True,text=True)
    row={'mutant':name,'status':'KILLED' if r.returncode==1 else 'SURVIVED' if r.returncode==0 else 'INVALID_RUN','returncode':r.returncode}
   rows.append(row);print(json.dumps(row),flush=True)
 output=ROOT/'host/build/evidence';output.mkdir(parents=True,exist_ok=True);(output/'mutants.json').write_text(json.dumps(rows,indent=2)+'\n')
 return 0 if all(x['status']=='KILLED' for x in rows) else 1
if __name__=='__main__':raise SystemExit(main())
