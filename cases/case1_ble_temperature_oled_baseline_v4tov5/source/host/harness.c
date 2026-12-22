/* Runs actual binding sources with a modeled controller. Never radio evidence. */
#include "fake_stack.h"
#include "sim_board.h"
#include "temperature_contract.h"
#include "temperature_app.h"
#include "tsvc.h"
#include "tsvc_port.h"
#if defined(BINDING_WB) == defined(BINDING_BNRG)
#error "Select exactly one BLE service binding"
#endif
#if defined(BINDING_WB)
#include "wb_fake.h"
#include "custom_stm.h"
#include "custom_app.h"
#define BINDING "stm32wb"
#define ADV_NAME "WB-T"
#else
#include "bnrg_stub.h"
#include "port_bluenrgms.h"
#define BINDING "bluenrgms"
#define ADV_NAME "F4-T"
#endif
#if defined(SOURCE_ORIGINAL)
#include "ble_temperature.h"
extern unsigned original_reads,original_failures;
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static FILE *trace;
static const char *scenario="stream";
static unsigned session,failures,notifications;
static uint32_t last_notify;
static bool hook_init=true,hook_disconn=true,binding_probe=false;
static void check(bool ok,const char *what){if(!ok){++failures;printf("FAIL %s\n",what);}}
static void record(const char *event,const char *chr,const char *value){
 if(trace)fprintf(trace,"{\"origin\":\"host_model\",\"binding\":\"%s\",\"scenario\":\"%s\",\"session\":%u,\"t\":%u,\"event\":\"%s\",\"char\":\"%s\",\"value\":\"%s\"}\n",BINDING,scenario,session,(unsigned)fake_now(),event,chr,value);
}
static void notify(const uint8_t uuid[16],const uint8_t *v,uint8_t n){
 char h[64]={0};for(unsigned i=0;i<n&&i<24;++i)snprintf(h+2*i,sizeof(h)-2*i,"%02x",v[i]);
 check(memcmp(uuid,temperature_uuid_temp,16)==0&&n==2,"TEMP-only two-byte notification");
 if(notifications&&strcmp(scenario,"wrap")&&strcmp(scenario,"uptime"))
  check((uint32_t)(fake_now()-last_notify)>=1000u,"no early or duplicate sample");
 last_notify=fake_now();++notifications;record("notify","TEMP",h);
}
static void step(uint32_t now){
 fake_set_now(now);
#if defined(BINDING_WB)
 wb_timer_isr();wb_run_hci_task();wb_run_tasks();
 if(binding_probe) Custom_STM_Process(now,tsvc_connected());
#elif defined(SOURCE_ORIGINAL)
 BLE_Temperature_Process();
#else
 port_bluenrgms_process(now);temperature_step(now);
#endif
}
static void advance(uint32_t ms){for(uint32_t t=0;t<ms;t+=100u)step(fake_now()+100u);}
static bool advertising(void){step(fake_now());for(unsigned i=0;i<120&&!fake_advertising();++i)advance(100);return fake_advertising();}
static void read_temp(void){uint8_t b[8],n=0;char h[32]={0};check(fake_peer_read(temperature_uuid_temp,b,&n)&&n==2,"TEMP readable");for(unsigned i=0;i<n;++i)snprintf(h+2*i,sizeof(h)-2*i,"%02x",b[i]);record("read","TEMP",h);}
static void subscribe(bool on){check(fake_peer_write_cccd(temperature_uuid_temp,on?1:0),"CCCD accepted");record(on?"subscribe":"unsubscribe","TEMP",on?"0100":"0000");advance(100);}
static void disconnect(void){fake_peer_disconnect();record("disconnect","","");advance(100);}
static void boot(FILE *cmd){
 sim_board_reset();fake_reset(BINDING,cmd);fake_set_notify_sink(notify);
 if(!strcmp(scenario,"startup")){
#if defined(BINDING_WB)
 fake_inject("aci_gatt_update_char_value",0,1,0x64);
#else
 fake_inject("aci_gatt_update_char_value",1,1,0x64);
#endif
 }
 if(!strcmp(scenario,"advretry"))fake_inject("aci_gap_set_discoverable",0,7,0x0c);
#if defined(BINDING_WB)
 wb_template_set_hooks(hook_init,hook_disconn);wb_template_boot();
#elif defined(SOURCE_ORIGINAL)
 fake_forbid_dispatch_commands(true);HAL_Delay(150);uint8_t st=BLE_Temperature_Init(2500);check(!strcmp(scenario,"startup")?st!=0:st==0,"original init status");
#else
 fake_forbid_dispatch_commands(true);HAL_Delay(150);check(port_bluenrgms_init()==0,"legacy init");
#if defined(TEMP_VARIANT_LIVE)
 temperature_init(&temperature_config_live,HAL_GetTick());
#else
 temperature_init(&temperature_config_fixture,HAL_GetTick());
#endif
#endif
}
int main(int argc,char **argv){
 FILE *cmd=NULL;unsigned sessions=3;const char *checks=NULL;
 for(int i=1;i<argc;++i){
  if(!strcmp(argv[i],"--trace")&&i+1<argc)trace=fopen(argv[++i],"w");
  else if(!strcmp(argv[i],"--cmdlog")&&i+1<argc)cmd=fopen(argv[++i],"w");
  else if(!strcmp(argv[i],"--scenario")&&i+1<argc)scenario=argv[++i];
  else if(!strcmp(argv[i],"--sessions")&&i+1<argc)sessions=(unsigned)atoi(argv[++i]);
  else if(!strcmp(argv[i],"--checks")&&i+1<argc)checks=argv[++i];
  else if(!strcmp(argv[i],"--hooks")&&i+1<argc){const char *h=argv[++i];hook_init=strstr(h,"init")!=NULL;hook_disconn=strstr(h,"disconn")!=NULL;}
  else {fprintf(stderr,"invalid argument %s\n",argv[i]);return 2;}
 }
 if(!trace||!cmd||sessions<1||sessions>32)return 2;
 binding_probe=checks!=NULL;boot(cmd);
 if(!strcmp(scenario,"startup")){
  check(!fake_advertising(),"startup failure withholds advertising");
#if !defined(SOURCE_ORIGINAL)
  check(!temperature_ready(),"startup publication failure is terminal until reset");
#endif
  goto done;
 }
#if !defined(SOURCE_ORIGINAL)
 if(checks){
#if defined(BINDING_WB)
  if(!temperature_ready()) {
   (void)temperature_init(&temperature_config_fixture,fake_now());
   Custom_STM_Advertise();
  }
#endif
  uint8_t n=0,props=0,v[8]={0};
  if(strstr(checks,"service"))check(fake_gatt_has_service(temperature_uuid_service),"service exists");
  if(strstr(checks,"chars"))check(fake_gatt_char(temperature_uuid_temp,&n,&props,v)&&n==2&&props==0x12,"Read Notify two bytes");
  if(strstr(checks,"update")){uint8_t value[2]={0xf3,0xfd};check(port_ble_update(TSVC_TEMP,value,2)==0,"value update accepted");check(fake_gatt_char(temperature_uuid_temp,&n,&props,v)&&n==2&&v[0]==0xf3&&v[1]==0xfd,"exact update bytes");}
  if(strstr(checks,"link")||strstr(checks,"cccd")){tsvc_init(NULL);check(advertising(),"connectable before link check");fake_peer_connect();advance(100);check(tsvc_connected(),"link event");if(strstr(checks,"cccd")){subscribe(true);check(tsvc_subscribed(TSVC_TEMP),"CCCD enabled using target layout");subscribe(false);check(!tsvc_subscribed(TSVC_TEMP),"CCCD disabled");}disconnect();check(!tsvc_connected(),"disconnect event");}
  if(strstr(checks,"adv")){check(advertising()&&fake_adv_has_uuid(temperature_uuid_service),"initial advertising");fake_peer_connect();advance(100);disconnect();check(advertising()&&fake_adv_has_uuid(temperature_uuid_service),"restart advertising");}
  goto done;
 }
#endif

 /* Source and target init times share the declared 150 ms sensor readiness delay. */
 for(session=1;session<=sessions;++session){
  check(advertising(),"advertising/restart eventually succeeds");record("adv","",fake_adv_name());
  check(!strcmp(fake_adv_name(),ADV_NAME),"advertised board name");
  check(fake_adv_has_uuid(temperature_uuid_service),"advertised UUID");
  check(fake_gatt_has_service(temperature_uuid_service),"service exists");
  uint8_t n=0,p=0,v[8];check(fake_gatt_char(temperature_uuid_temp,&n,&p,v)&&n==2&&p==0x12,"Read Notify fixed length");
  fake_peer_connect();record("connect","","");advance(100);read_temp();
#if !defined(SOURCE_ORIGINAL)
  check(tsvc_connected(),"connection reaches service");
#endif
  unsigned before=notifications;advance(1200);check(notifications==before,"no notification before subscription");read_temp();
  subscribe(true);
#if !defined(SOURCE_ORIGINAL)
  check(tsvc_subscribed(TSVC_TEMP),"target field layout decodes CCCD");
#endif
  before=notifications;
  if(!strcmp(scenario,"refusal"))fake_inject("aci_gatt_update_char_value",0,2,0x64);
  if(!strcmp(scenario,"fault"))fake_inject("aci_gatt_update_char_value",0,7,0x64);
  advance(12000);check(notifications>=before+3,"continuous notifications continue beyond three values");
  subscribe(false);before=notifications;advance(1200);check(notifications==before,"unsubscribe suppresses notifications");read_temp();
  subscribe(true);advance(2200);check(notifications>=before+2,"resubscription resumes streaming");
  if(!strcmp(scenario,"rapid")){
   fake_inject("aci_gatt_update_char_value",0,1,0x64);advance(1000);
  }
  disconnect();before=notifications;if(strcmp(scenario,"rapid"))advance(1200);check(notifications==before,"disconnected sampling produces no notification");
  if(!strcmp(scenario,"wrap"))step(UINT32_MAX-499u);
  if(!strcmp(scenario,"uptime"))step(fake_now()+2160000000u);
  if(checks&&strstr(checks,"update"))read_temp();
 }

 done:
 check(fake_violations()==0,"no ACI in ISR or forbidden dispatcher");
 fprintf(trace,"{\"event\":\"result\",\"origin\":\"host_model\",\"sessions\":%u,\"failures\":%u,\"notifications\":%u,\"violations\":%u,\"refusals\":%u}\n",(!strcmp(scenario,"startup")||checks)?0u:sessions,failures,notifications,fake_violations(),fake_refusals());
 fclose(trace);fclose(cmd);printf("%s %s: %s (%u failures, %u notifications)\n",BINDING,scenario,failures?"FAIL":"PASS",failures,notifications);return failures?1:0;
}
