#ifndef UART_PORT_H
#define UART_PORT_H

#include <stdbool.h>
#include <stdint.h>

/* All that the application knows about the UART. Each board supplies uart_port.c. */
bool uart_port_init(void);
bool uart_port_send(const uint8_t *data, uint16_t size);

#endif
