#include "temperature_app.h"
#include "temperature_contract.h"
#include "board.h"
#include "tsvc.h"
#include <string.h>
const temperature_config_t temperature_config_fixture={true};
const temperature_config_t temperature_config_live={false};
static struct {temperature_config_t cfg;bool ready;uint32_t last_ms;uint8_t next;temperature_stats_t stats;} s;
static bool sample(void){
 int16_t centi;
 if(s.cfg.fixture){centi=temperature_fixture[s.next];s.next=(uint8_t)((s.next+1u)%TEMP_FIXTURE_LEN);}
 else if(!board_temp_read(&centi)){++s.stats.sensor_errors;return false;}
 ++s.stats.samples;s.stats.last_temperature_centi=centi;tsvc_publish_temp(centi);return true;
}
bool temperature_init(const temperature_config_t *cfg,uint32_t now_ms){
 memset(&s,0,sizeof s);s.cfg=*cfg;s.last_ms=now_ms;tsvc_init(0);board_led_fault(false);
 if(!sample()){board_led_fault(true);return false;}
 (void)tsvc_poll(now_ms);tsvc_stats_t stats;tsvc_get_stats(&stats);
 s.ready=stats.accepted==1u;if(!s.ready)board_led_fault(true);return s.ready;
}
bool temperature_ready(void){return s.ready;}
void temperature_step(uint32_t now_ms){
 if(!s.ready)return;
 /* Unsigned elapsed time preserves the source's long-uptime/wrap behavior. */
 if((uint32_t)(now_ms-s.last_ms)>=TEMP_SAMPLE_PERIOD_MS){s.last_ms=now_ms;sample();}
 if(!tsvc_poll(now_ms))board_led_fault(true);
}
void temperature_get_stats(temperature_stats_t *out){if(out)*out=s.stats;}
