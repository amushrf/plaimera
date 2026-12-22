#ifndef TSVC_PORT_H
#define TSVC_PORT_H
#include "tsvc.h"
/* All calls and upcalls run in task/main-loop context. */
int port_ble_status(void);
int port_ble_update(tsvc_char_t c,const uint8_t *value,uint8_t len);
bool port_ble_fault(void);
void tsvc_on_link(bool up);
void tsvc_on_cccd(tsvc_char_t c,bool notify_enabled);
#endif
