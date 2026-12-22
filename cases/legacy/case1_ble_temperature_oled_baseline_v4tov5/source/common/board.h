#ifndef BOARD_H
#define BOARD_H
#include <stdbool.h>
#include <stdint.h>
/* Task context. Output is valid only on true; failures never become 0 C. */
bool board_temp_read(int16_t *centi);
void board_led_fault(bool on);
#endif
