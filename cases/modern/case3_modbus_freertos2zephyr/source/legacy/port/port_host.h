#ifndef PORT_HOST_H
#define PORT_HOST_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>
void port_host_line_idle(void);
size_t port_host_exchange(const uint8_t *frame, size_t len, uint8_t *reply);
#endif
