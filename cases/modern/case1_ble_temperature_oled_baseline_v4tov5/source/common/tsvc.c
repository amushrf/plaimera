#include "tsvc.h"
#include "tsvc_port.h"
#include <string.h>
static struct {
 const tsvc_listener_t *listener;
 bool connected,subscribed,pending;
 uint32_t generation,pending_generation;
 uint8_t value[TEMP_TEMP_LEN];
 tsvc_stats_t stats;
} s;
void tsvc_init(const tsvc_listener_t *listener) {memset(&s,0,sizeof s);s.listener=listener;}
void tsvc_publish_temp(int16_t centi) {
 temperature_encode_temp(centi,s.value);s.pending=true;s.pending_generation=s.generation;
}
bool tsvc_poll(uint32_t now_ms) {
 (void)now_ms;
 if(s.pending) {
  s.pending=false;
  if(s.pending_generation!=s.generation)return !port_ble_fault();
  if(port_ble_update(TSVC_TEMP,s.value,TEMP_TEMP_LEN)!=0)++s.stats.refused;
  else {++s.stats.accepted;if(s.connected&&s.subscribed)++s.stats.notify_requests;}
 }
 return !port_ble_fault();
}
bool tsvc_connected(void){return s.connected;}
bool tsvc_subscribed(tsvc_char_t c){return c==TSVC_TEMP&&s.connected&&s.subscribed;}
void tsvc_get_stats(tsvc_stats_t *out){if(out)*out=s.stats;}
void tsvc_on_link(bool up){
 ++s.generation;s.pending=false;s.connected=up;s.subscribed=false;
 if(s.listener&&s.listener->on_link)s.listener->on_link(up);
}
void tsvc_on_cccd(tsvc_char_t c,bool enabled){
 if(c!=TSVC_TEMP||!s.connected)return;
 bool was=s.subscribed;s.subscribed=enabled;
 if(was!=enabled&&s.listener&&s.listener->on_subscribe)s.listener->on_subscribe(c,enabled);
}
