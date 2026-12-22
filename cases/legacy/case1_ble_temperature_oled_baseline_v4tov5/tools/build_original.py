#!/usr/bin/env python3
"""Build an isolated original snapshot; optional, separately recorded build repairs."""
import argparse,hashlib,json,pathlib,shutil,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[4]
CASE=ROOT/'cases/legacy/case1_ble_temperature_oled_baseline_v4tov5'
def main():
 p=argparse.ArgumentParser();p.add_argument('--compatibility',action='store_true');p.add_argument('--fixture',action='store_true');p.add_argument('--workdir',default='runs/original-build');a=p.parse_args()
 out=(ROOT/a.workdir).resolve();out.mkdir(parents=True,exist_ok=True);tree=out/'original'
 if tree.exists():raise SystemExit('choose a fresh work directory; existing evidence is retained')
 shutil.copytree(CASE/'reference/legacy',tree)
 links={'Drivers/STM32F4xx_HAL_Driver':'stm32f4xx_hal_driver','Drivers/CMSIS/Include':'STM32CubeF4/Drivers/CMSIS/Include','Drivers/CMSIS/Device/ST/STM32F4xx/Include':'cmsis_device_f4/Include','vendor/X-CUBE-BLE1':'X-CUBE-BLE1'}
 for name,target in links.items():
  dest=tree/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.symlink_to(CASE/'artifacts'/target,target_is_directory=True)
 cmd=['make','-C',str(tree),'-j4','binary'];repairs=[]
 if a.compatibility:
  if a.fixture:
   fixture=CASE/'reference/legacy_build_overlay/tmp125_fixture.c';shutil.copy2(fixture,tree/'Core/Src/tmp125.c');repairs.append({'path':'Core/Src/tmp125.c','test_only':True,'overlay_sha256':hashlib.sha256(fixture.read_bytes()).hexdigest()})
  config=CASE/'reference/legacy_build_overlay/stm32f4xx_hal_conf.h';shutil.copy2(config,tree/'Core/Inc/stm32f4xx_hal_conf.h');repairs.append({'path':'Core/Inc/stm32f4xx_hal_conf.h','overlay_sha256':hashlib.sha256(config.read_bytes()).hexdigest()})
  linker=tree/'STM32F407VGTx_FLASH.ld';linker.write_text(linker.read_text().replace('  /DISCARD/ : { libc.a (*) libm.a (*) libgcc.a (*) }','  /* Standard C helpers retained by the compatibility build. */'))
  repairs.append({'path':linker.name,'change':'remove wholesale discard of C/math/compiler runtime archives'})
  modules=['','_cortex','_rcc','_rcc_ex','_gpio','_exti','_dma','_dma_ex','_spi','_pwr','_pwr_ex','_flash','_flash_ex']
  sources=[str(x.relative_to(tree)) for x in sorted((tree/'Core/Src').glob('*.c'))]+['Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal'+x+'.c' for x in modules]
  sources+=['vendor/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS/'+x for x in ['hci/hci_le.c','hci/hci_tl_patterns/Basic/hci_tl.c','hci/controller/bluenrg_gap_aci.c','hci/controller/bluenrg_gatt_aci.c','hci/controller/bluenrg_hal_aci.c','utils/ble_list.c']]
  cmd+=['C_SOURCES='+' '.join(sources),'CFLAGS=-mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -std=c11 -Wall -Wextra -Werror -Wno-unused-parameter -Wno-sign-compare -ffunction-sections -fdata-sections -Og -g3']
  repairs.append({'change':'select required HAL modules instead of every driver/template source; tolerate vendor unused-parameter/sign-compare warnings'})
 result=subprocess.run(cmd,capture_output=True,text=True,timeout=600);(out/'build.log').write_text(result.stdout+result.stderr)
 (out/'result.json').write_text(json.dumps({'source_commit':'fb85ebc09b9132c9a18a8483651713a9b69d81ea','compatibility':a.compatibility,'variant':'fixture' if a.fixture else 'live','repairs':repairs,'command':cmd,'returncode':result.returncode},indent=2)+'\n')
 print('PASS' if result.returncode==0 else 'FAIL',out/'build.log');return result.returncode
if __name__=='__main__':raise SystemExit(main())
