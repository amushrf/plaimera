/* Register map and behavior of the sensor node. Portable C, no stack or RTOS header.
 * Both bindings call these functions; a migration may not edit this file. */
#ifndef NODE_APP_H
#define NODE_APP_H
#include <stdbool.h>
#include <stdint.h>

#define NODE_UNIT_ID 0x0A
#define NODE_BAUD 19200

/* All addresses are zero-based protocol addresses, as they appear in a frame. */
#define NODE_INPUT_COUNT 3    /* 0 temperature (int16, 0.01 degC), 1 status, 2 sample count */
#define NODE_HOLDING_COUNT 3  /* 0 sample period (1..3600 s), 1 alarm threshold (int16), 2 scratch */
#define NODE_COIL_COUNT 2     /* 0 alarm enable, 1 clear sample count (reads as 0) */

void node_app_init(void);
void node_app_tick_1s(void);

/* Each returns 0, or -1 when the address or the value is not accepted. */
int node_input_read(uint16_t addr, uint16_t *value);
int node_holding_read(uint16_t addr, uint16_t *value);
int node_holding_check(uint16_t addr, uint16_t value);
int node_holding_write(uint16_t addr, uint16_t value);
int node_coil_read(uint16_t addr, bool *value);
int node_coil_write(uint16_t addr, bool value);
#endif
