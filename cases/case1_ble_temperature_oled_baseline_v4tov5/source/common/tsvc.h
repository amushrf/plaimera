#ifndef TSVC_H
#define TSVC_H
#include <stdbool.h>
#include <stdint.h>
#include "temperature_contract.h"
typedef enum {TSVC_TEMP=0,TSVC_CHAR_COUNT} tsvc_char_t;
typedef struct {void (*on_link)(bool up);void (*on_subscribe)(tsvc_char_t c,bool enabled);} tsvc_listener_t;
typedef struct {uint32_t accepted,refused,notify_requests,overflow;} tsvc_stats_t;
void tsvc_init(const tsvc_listener_t *listener);
/* A single current value, not a history queue. Each attempt is consumed,
 * including refusal, as in the original continuous publisher. */
void tsvc_publish_temp(int16_t centi);
bool tsvc_poll(uint32_t now_ms);
bool tsvc_connected(void);
bool tsvc_subscribed(tsvc_char_t c);
void tsvc_get_stats(tsvc_stats_t *out);
#endif
