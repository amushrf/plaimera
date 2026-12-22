#include "temperature_app.h"
#include "temperature_contract.h"
#include "tsvc.h"
#include "tsvc_port.h"
#include "sim_board.h"
#include "tmp125.h"
#include <stdio.h>
#include <string.h>
static unsigned checks,failed,updates;
static int refuse;
static int16_t value;
#define CHECK(x) do{++checks;if(!(x)){++failed;printf("FAIL line %u: %s\n",(unsigned)__LINE__,#x);}}while(0)
int port_ble_status(void){return 0;}
bool port_ble_fault(void){return false;}
int port_ble_update(tsvc_char_t c,const uint8_t *v,uint8_t len){
 CHECK(c==TSVC_TEMP&&len==2);++updates;if(refuse)return 0x64;value=(int16_t)((uint16_t)v[0]|((uint16_t)v[1]<<8));return 0;
}
int main(void){
 for(int q=-160;q<=500;++q){
  uint16_t r=((uint16_t)q&0x3ffu)<<5;if(r&0x20u)r|=0x1fu;
  int16_t c=0;CHECK(tmp125_decode((uint8_t)(r>>8),(uint8_t)r,&c));CHECK(c==q*25);
 }
 int16_t c;CHECK(!tmp125_decode(0xff,0xff,&c));CHECK(!tmp125_decode(0x0c,0x81,&c));
 uint8_t b[2];temperature_encode_temp(-525,b);CHECK(b[0]==0xf3&&b[1]==0xfd);
 sim_board_reset();temperature_init(&temperature_config_fixture,0);CHECK(value==2500);
 unsigned u=updates;temperature_step(500);temperature_step(999);CHECK(updates==u);
 temperature_step(1000);CHECK(value==-525);temperature_step(2000);CHECK(value==3125);temperature_step(3000);CHECK(value==2500);
 tsvc_on_link(true);tsvc_on_cccd(TSVC_TEMP,true);CHECK(tsvc_subscribed(TSVC_TEMP));
 temperature_step(4000);CHECK(value==-525);tsvc_on_link(false);tsvc_on_link(true);tsvc_on_cccd(TSVC_TEMP,true);temperature_step(5000);CHECK(value==3125);
 refuse=1;temperature_step(6000);CHECK(value==3125);u=updates;refuse=0;temperature_step(6100);CHECK(updates==u);temperature_step(7000);CHECK(value==-525);
 tsvc_publish_temp(1111);tsvc_on_link(false);tsvc_on_link(true);tsvc_on_cccd(TSVC_TEMP,true);u=updates;(void)tsvc_poll(7100);CHECK(updates==u);
 sim_board_reset();temperature_init(&temperature_config_live,0);CHECK(value==2500);sim_board_fail_reads(2);temperature_step(1000);temperature_step(2000);CHECK(value==2500);sim_board_set_temp(-525);temperature_step(3000);CHECK(value==-525);
 temperature_stats_t stats;temperature_get_stats(&stats);CHECK(stats.sensor_errors==2&&stats.samples==2);
 temperature_init(&temperature_config_fixture,UINT32_MAX-500u);temperature_step(499u);CHECK(value==-525);temperature_step(2160000499u);CHECK(value==3125);
 sim_board_reset();sim_board_fail_reads(1);CHECK(!temperature_init(&temperature_config_live,0));CHECK(!temperature_ready());u=updates;temperature_step(1000);CHECK(updates==u);
 refuse=1;CHECK(!temperature_init(&temperature_config_fixture,0));CHECK(!temperature_ready());refuse=0;
 printf("%u checks; %u failed\n",checks,failed);return failed?1:0;
}
